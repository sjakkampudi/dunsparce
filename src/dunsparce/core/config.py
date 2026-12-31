"""Experiment configuration: TOML, validation, and assembly into runnable components.

`assemble()` reports every problem it can find at once, as a `ConfigError`.
"""

from __future__ import annotations

import contextlib
import difflib
import hashlib
import importlib.metadata
import inspect
import os
import subprocess
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from dunsparce.core.environment import Environment
from dunsparce.core.navigation import CAPABILITY, nav_reader
from dunsparce.core.protocols import ActionAdapter, Agent, Emulator, Game, ObservationAdapter
from dunsparce.core.registry import UnknownComponent, resolve
from dunsparce.core.resources import ResourceCatalog, ResourceError, discover, select
from dunsparce.core.states import load_state_file
from dunsparce.core.trace import SCHEMA_VERSION
from dunsparce.core.types import Limits, RomInfo, Scenario, StateFile

ROM_ENV = "DUNSPARCE_ROM"


class ConfigError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


# -- schema -----------------------------------------------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ComponentConfig(BaseModel):
    """`type` plus component-specific options, which the component itself validates."""

    model_config = ConfigDict(extra="allow")
    type: str

    @property
    def options(self) -> dict[str, Any]:
        return dict(self.model_extra or {})


class RomConfig(_Strict):
    path: str | None = None


class ObservationConfig(BaseModel):
    """`parts` plus one options table per part, e.g. `screen = { scale = 3 }`."""

    model_config = ConfigDict(extra="allow")
    parts: list[str] = Field(default_factory=lambda: ["screen"], min_length=1)

    def options_for(self, part: str) -> dict[str, Any]:
        value = (self.model_extra or {}).get(part, {})
        return dict(value) if isinstance(value, Mapping) else {}


class LimitsConfig(_Strict):
    steps: int | None = Field(default=None, ge=1)
    frames: int | None = Field(default=None, ge=1)
    wall_seconds: float | None = Field(default=None, gt=0)
    spend_usd: Decimal | None = Field(default=None, gt=0)
    consecutive_invalid: int | None = Field(default=None, ge=1)
    allow_unknown_cost: bool | None = None


class ResourcesConfig(_Strict):
    pinned: list[str] = Field(default_factory=list)  # handed over in full
    catalog: list[str] = Field(default_factory=list)  # id patterns; summaries, bodies on request


class TraceConfig(_Strict):
    dir: str = "runs"
    checkpoint_every: int | None = Field(default=50, ge=1)
    console: bool = True


class ExperimentConfig(_Strict):
    scenario: str
    seed: int = 0
    rom: RomConfig = Field(default_factory=RomConfig)
    emulator: ComponentConfig
    observation: ObservationConfig = Field(default_factory=ObservationConfig)
    actions: ComponentConfig
    agent: ComponentConfig
    limits: LimitsConfig = Field(default_factory=LimitsConfig)
    resources: ResourcesConfig = Field(default_factory=ResourcesConfig)
    trace: TraceConfig = Field(default_factory=TraceConfig)


# -- loading and overrides ------------------------------------------------------------------


def load_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as f:
            return tomllib.load(f)
    except FileNotFoundError as exc:
        raise ConfigError([f"experiment file not found: {path}"]) from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError([f"{path}: invalid TOML: {exc}"]) from exc


def parse_value(text: str) -> Any:
    """`--set` values are TOML literals when they parse as one, else plain strings."""
    try:
        return tomllib.loads(f"v = {text}")["v"]
    except tomllib.TOMLDecodeError:
        return text


def apply_overrides(raw: dict[str, Any], overrides: list[str]) -> list[str]:
    problems = []
    for item in overrides:
        key, sep, value = item.partition("=")
        if not sep or not key:
            problems.append(f"--set {item!r}: expected key=value")
            continue
        node = raw
        parts = key.strip().split(".")
        for part in parts[:-1]:
            child = node.setdefault(part, {})
            if not isinstance(child, dict):
                problems.append(f"--set {key}: {part!r} is not a table")
                break
            node = child
        else:
            node[parts[-1]] = parse_value(value.strip())
    return problems


def _format_validation(exc: ValidationError, model: type[BaseModel]) -> list[str]:
    problems = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"])
        if err["type"] == "extra_forbidden":
            known = _fields_at(model, err["loc"][:-1])
            hint = difflib.get_close_matches(str(err["loc"][-1]), known, n=1)
            msg = f"{loc}: unknown key" + (f" (did you mean {hint[0]!r}?)" if hint else "")
        elif err["type"] == "missing":
            msg = f"{loc}: required key is missing"
        else:
            msg = f"{loc}: {err['msg']}"
        problems.append(msg)
    return problems


def _fields_at(model: type[BaseModel], loc: tuple) -> list[str]:
    for part in loc:
        info = model.model_fields.get(str(part))
        annotation = getattr(info, "annotation", None)
        if not (isinstance(annotation, type) and issubclass(annotation, BaseModel)):
            return []
        model = annotation
    return list(model.model_fields)


# -- assembly -----------------------------------------------------------------------------------


def _construct(kind: str, cls: type, options: Mapping[str, Any], **injected: Any) -> Any:
    """Build a component, turning bad options into readable problems."""
    sig = inspect.signature(cls)
    params = sig.parameters
    accepts_any = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
    problems = []
    if not accepts_any:
        allowed = [n for n in params if n not in injected]
        for key in options:
            if key not in params or key in injected:
                hint = difflib.get_close_matches(key, allowed, n=1)
                problems.append(
                    f"{kind}: unknown option {key!r}"
                    + (f" (did you mean {hint[0]!r}?)" if hint else "")
                    + (f"; valid options: {', '.join(allowed)}" if allowed and not hint else "")
                )
    if problems:
        raise ConfigError(problems)
    kwargs = {k: v for k, v in injected.items() if k in params or accepts_any}
    try:
        return cls(**kwargs, **options)
    except (TypeError, ValueError) as exc:
        raise ConfigError([f"{kind}: {exc}"]) from exc


@dataclass
class Assembly:
    config: ExperimentConfig
    resolved: dict[str, Any]
    scenario: Scenario
    game: Game
    emulator: Emulator
    observers: list[ObservationAdapter]
    actions: ActionAdapter
    agent: Agent
    limits: Limits
    rom: bytes
    rom_info: RomInfo
    start_state: bytes | None
    start_description: dict[str, Any] = field(default_factory=dict)
    resources: ResourceCatalog = field(default_factory=ResourceCatalog)

    def environment(self) -> Environment:
        return Environment(self.emulator, self.game, self.observers, self.actions)

    def manifest(
        self,
        run_id: str,
        label: str | None = None,
        group: str | None = None,
        trial: int | None = None,
    ) -> dict[str, Any]:
        specs = self.actions.specs()
        parts = {}
        for observer in self.observers:
            for name, spec in observer.parts.items():
                parts[name] = {"kind": spec.kind, "visibility": spec.visibility}
        return {
            "schema_version": SCHEMA_VERSION,
            "run_id": run_id,
            "label": label,
            "group": group,
            "trial": trial,
            "scenario": self.scenario.id,
            "game": self.game.id,
            "seed": self.config.seed,
            "config": self.resolved,
            "limits": _jsonable_limits(self.limits),
            "git": git_info(),
            "packages": package_versions(),
            "rom": {"sha1": self.rom_info.sha1, "title": self.rom_info.title},
            "start": self.start_description,
            "emulator": {
                "name": self.emulator.name,
                "version": self.emulator.version,
                "platform": self.emulator.platform,
            },
            "display": dict(getattr(self.emulator, "display", {}) or {}),
            "agent": dict(self.agent.identity),
            "resources": self.resources.records(),
            "assistance": {
                "observation": parts,
                "actions": [{"name": s.name, "level": s.level} for s in specs]
                + [dict(a) for a in getattr(self.agent, "extra_actions", ()) or ()],
                "action_timing": dict(getattr(self.actions, "assistance", {}) or {}),
                "goal": self.scenario.goal,
                **(
                    {"briefing": self.scenario.briefing}
                    if getattr(self.agent, "briefing_enabled", False)
                    else {}
                ),
                "resources": [
                    {k: r[k] for k in ("id", "kind", "scope", "selection")}
                    for r in self.resources.records()
                ],
                "memory": getattr(self.agent, "memory", None),
                **(
                    {"observation_aids": aids}
                    if (
                        aids := {
                            o.id: dict(a)
                            for o in self.observers
                            if (a := getattr(o, "assistance", None))
                        }
                    )
                    else {}
                ),
                **(
                    {"navigation": self.agent.navigation}
                    if getattr(self.agent, "navigation", None) is not None
                    else {}
                ),
                "save_state_access": False,
                "progress_feedback": False,
            },
        }

    def close(self) -> None:
        for closer in (self.agent.close, self.emulator.close):
            with contextlib.suppress(Exception):  # closing must not mask the run's outcome
                closer()


def _jsonable_limits(limits: Limits) -> dict[str, Any]:
    out = dict(vars(limits))
    if out["spend_usd"] is not None:
        out["spend_usd"] = str(out["spend_usd"])
    return out


def assemble(
    raw: Mapping[str, Any],
    *,
    base_dir: Path | None = None,
    start_state: tuple[bytes, dict[str, Any]] | None = None,
) -> Assembly:
    """Validate a configuration and build every component, reporting all problems at once.

    `start_state` (bytes and a description) replaces the scenario's own start, for replay.
    """
    start_override = start_state
    base_dir = base_dir or Path.cwd()
    problems: list[str] = []
    resolved = dict(raw)

    try:
        config = ExperimentConfig.model_validate(resolved)
    except ValidationError as exc:
        problems.extend(_format_validation(exc, ExperimentConfig))
        config = None

    # Component types are checked even when other keys are invalid, so that one run of
    # `check` lists everything.
    classes: dict[str, type] = {}
    for kind, key in (("emulator", "emulator"), ("actions", "actions"), ("agent", "agent")):
        name = raw.get(key, {}).get("type") if isinstance(raw.get(key), Mapping) else None
        if isinstance(name, str):
            try:
                classes[kind] = resolve(kind, name)
            except UnknownComponent as exc:
                problems.append(f"{key}.type: {exc}")
    scenario_id = raw.get("scenario")
    game = scenario = None
    if isinstance(scenario_id, str):
        game_id, _, _ = scenario_id.partition("/")
        try:
            game = resolve("game", game_id)()
            scenario = game.scenarios().get(scenario_id)
            if scenario is None:
                known = ", ".join(sorted(game.scenarios()))
                problems.append(f"scenario: unknown scenario {scenario_id!r} (known: {known})")
        except UnknownComponent as exc:
            problems.append(f"scenario: {exc}")

    if config is None or len(classes) < 3 or scenario is None or game is None:
        raise ConfigError(problems or ["configuration is incomplete"])

    # Components.
    def build(kind: str, cls: type, options: Mapping[str, Any], **injected: Any) -> Any:
        try:
            return _construct(kind, cls, options, **injected)
        except ConfigError as exc:
            problems.extend(exc.problems)
            return None

    emulator = build("emulator", classes["emulator"], config.emulator.options)
    agent = build("agent", classes["agent"], config.agent.options)
    observers = []
    for part in config.observation.parts:
        try:
            cls = resolve("observation", part)
        except UnknownComponent as exc:
            problems.append(f"observation.parts: {exc}")
            continue
        observer = build(f"observation.{part}", cls, config.observation.options_for(part))
        if observer is not None:
            observers.append(observer)
    actions = None
    if emulator is not None:
        actions = build(
            "actions",
            classes["actions"],
            config.actions.options,
            buttons=emulator.buttons,
            nav=nav_reader(game),  # passed only to adapters that take it
        )

    # Compatibility.
    if emulator is not None:
        if game.platform != emulator.platform:
            problems.append(
                f"platform mismatch: game {game.id!r} runs on {game.platform!r}, "
                f"emulator {emulator.name!r} is {emulator.platform!r}"
            )
        game_provides = {f"game:{game.id}"} | ({CAPABILITY} if nav_reader(game) else set())
        for observer in observers:
            available = set(emulator.capabilities) | game_provides
            missing = set(observer.requires) - available
            if CAPABILITY in missing:
                problems.append(
                    f"observation {observer.id!r} needs the {CAPABILITY} capability, which "
                    f"game {game.id!r} does not offer"
                )
                missing.discard(CAPABILITY)
            if missing:
                problems.append(
                    f"observation {observer.id!r} needs {sorted(missing)}, which emulator "
                    f"{emulator.name!r} does not provide"
                )
    if agent is not None:
        offered = {name for observer in observers for name in observer.parts}
        for part, why in dict(getattr(agent, "requires_parts", {}) or {}).items():
            if part not in offered:
                problems.append(
                    f"{why} needs observation part {part!r}: add it to observation.parts"
                )
        if actions is not None:
            names = {spec.name for spec in actions.specs()}
            for action, why in dict(getattr(agent, "requires_actions", {}) or {}).items():
                if action not in names:
                    problems.append(
                        f"{why} needs the {action!r} action, which the actions do not offer"
                    )
        if getattr(agent, "briefing_enabled", False) and not scenario.briefing:
            problems.append(f"agent.briefing is on, but scenario {scenario.id!r} has no briefing")
        for observer in observers:
            for name, spec in observer.parts.items():
                if spec.kind not in agent.accepts:
                    problems.append(
                        f"agent {agent.identity.get('type')!r} does not accept {spec.kind!r} "
                        f"parts, but observation part {name!r} is {spec.kind!r}"
                    )

    # Limits: scenario defaults, overridden by the experiment.
    merged = dict(scenario.default_limits)
    merged.update(config.limits.model_dump(exclude_none=True))
    limits = None
    if "steps" not in merged:
        problems.append(f"limits.steps: required (scenario {scenario.id!r} sets no default)")
    else:
        if merged.get("spend_usd") is not None:
            merged["spend_usd"] = Decimal(str(merged["spend_usd"]))
        limits = Limits(**merged)
        if (
            limits.spend_usd is not None
            and agent is not None
            and not agent.reports_cost
            and not limits.allow_unknown_cost
        ):
            problems.append(
                f"limits.spend_usd is set but agent {agent.identity.get('type')!r} does not "
                "report cost; remove the spend limit or set limits.allow_unknown_cost = true"
            )

    # ROM.
    rom, rom_info = b"", None
    rom_path = config.rom.path or os.environ.get(ROM_ENV)
    if game.rom_required:
        if not rom_path:
            problems.append(f"rom.path: no ROM configured; set rom.path or {ROM_ENV}")
        else:
            path = Path(rom_path)
            path = path if path.is_absolute() else base_dir / path
            if not path.is_file():
                problems.append(f"rom.path: ROM not found: {path}")
            else:
                rom = path.read_bytes()
    try:
        if rom or not game.rom_required:
            rom_info = game.identify(rom)
    except ValueError as exc:
        problems.append(f"rom: {exc}")

    # Start state.
    start_state = None
    start_description: dict[str, Any] = {"type": "power_on"}
    if start_override is not None:
        start_state, start_description = start_override
    elif isinstance(scenario.start, StateFile):
        path = scenario.start.path
        path = path if path.is_absolute() else base_dir / path
        hint = f"; build it with: dunsparce state build {scenario.game}/{path.stem}"
        if rom_info is None or emulator is None:
            if not path.is_file():
                problems.append(f"start state not found: {path}{hint}")
        else:
            loaded, state_problems = load_state_file(path, rom_info.sha1, emulator)
            if loaded is None:
                problems.extend(p + hint for p in state_problems)
            else:
                problems.extend(state_problems)
                start_state = loaded.data
                start_description = {
                    "type": "state_file",
                    "path": str(scenario.start.path),
                    "sha256": loaded.sha256,
                    "made_by": loaded.sidecar.get("made_by"),
                    "description": loaded.sidecar.get("description"),
                }

    # Resources contributed by the components, selected by the experiment.
    catalog = ResourceCatalog()
    directories = [
        path
        for component in (game, *observers, actions)
        if (path := getattr(component, "resources_path", None)) is not None and path.is_dir()
    ]
    try:
        catalog, resource_problems = select(
            discover(directories), config.resources.pinned, config.resources.catalog
        )
        problems.extend(resource_problems)
    except ResourceError as exc:
        problems.append(f"resources: {exc}")

    if problems:
        if emulator is not None:
            emulator.close()
        raise ConfigError(problems)

    assert emulator and actions and agent and limits and rom_info
    resolved["limits"] = _jsonable_limits(limits)
    return Assembly(
        config=config,
        resolved=resolved,
        scenario=scenario,
        game=game,
        emulator=emulator,
        observers=observers,
        actions=actions,
        agent=agent,
        limits=limits,
        rom=rom,
        rom_info=rom_info,
        start_state=start_state,
        start_description=start_description,
        resources=catalog,
    )


# -- provenance ---------------------------------------------------------------------------------


def git_info() -> dict[str, Any]:
    def git(*args: str) -> str | None:
        try:
            out = subprocess.run(
                ["git", *args], capture_output=True, text=True, timeout=5, check=True
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return out.stdout.strip()

    commit = git("rev-parse", "HEAD")
    status = git("status", "--porcelain")
    return {"commit": commit, "dirty": None if status is None else bool(status)}


def package_versions() -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for name in ("dunsparce", "pyboy", "pillow", "pydantic", "pydantic-ai-slim"):
        try:
            out[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            out[name] = None
    return out


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
