"""Command-line entry point.

Exit codes: 0 for any orderly stop, 2 for configuration errors, 1 for crashes, 3 when a
replay does not reproduce its run.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import secrets
import sys
import webbrowser
from pathlib import Path

from dunsparce.core.config import (
    ROM_ENV,
    Assembly,
    ConfigError,
    apply_overrides,
    assemble,
    load_toml,
)
from dunsparce.core.registry import UnknownComponent, resolve
from dunsparce.core.runner import ResumePoint, Runner, RunResult
from dunsparce.core.states import build_state
from dunsparce.core.trace import ConsoleSink, JsonlSink, RunDirectory, new_run_id, utc_now
from dunsparce.core.types import AgentError
from dunsparce.tools.replay import replay_run
from dunsparce.tools.runs import (
    RunNotFound,
    RunRecord,
    diff_runs,
    iter_runs,
    load_run,
    summary_line,
)
from dunsparce.tools.view import write_view

EXIT_OK, EXIT_CRASH, EXIT_CONFIG, EXIT_MISMATCH = 0, 1, 2, 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dunsparce", description="Run and inspect autonomous gameplay experiments."
    )
    sub = parser.add_subparsers(dest="command", metavar="command")

    def experiment_args(p: argparse.ArgumentParser, optional: bool = False) -> None:
        p.add_argument(
            "experiment", type=Path, nargs="?" if optional else None, help="experiment TOML file"
        )
        p.add_argument(
            "--set",
            dest="overrides",
            action="append",
            default=[],
            metavar="KEY=VALUE",
            help="override a configuration key, e.g. limits.steps=20 (repeatable)",
        )

    run = sub.add_parser("run", help="run an experiment")
    experiment_args(run, optional=True)
    run.add_argument("--label", help="a name for this run, shown by `dunsparce runs`")
    run.add_argument(
        "--from",
        dest="from_run",
        type=Path,
        metavar="RUN",
        help="re-run the exact resolved configuration of an earlier run",
    )
    run.add_argument(
        "--trials",
        type=int,
        default=1,
        metavar="N",
        help="run N times with seeds seed..seed+N-1, as separate runs sharing a group id",
    )
    run.add_argument(
        "--window",
        action="store_true",
        help="show the game while the agent plays (same as --set emulator.window=true)",
    )
    check = sub.add_parser("check", help="assemble an experiment without running it")
    experiment_args(check)

    resume = sub.add_parser("resume", help="continue a stopped run from its last checkpoint")
    resume.add_argument("run", type=Path, help="run directory")
    resume.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="override a configuration key, e.g. limits.steps=500 (repeatable)",
    )
    resume.add_argument("--window", action="store_true", help="show the game while it plays")

    replay = sub.add_parser("replay", help="re-execute a run and verify its state hashes")
    replay.add_argument("run", type=Path, help="run directory")
    replay.add_argument("--window", action="store_true", help="play it in the emulator window")
    replay.add_argument("--speed", type=float, help="playback speed for --window and --video")
    replay.add_argument("--video", type=Path, metavar="OUT.gif", help="write a captioned GIF")
    replay.add_argument("--to-step", type=int, metavar="N", help="stop after step N")
    replay.add_argument(
        "--save-state", type=Path, metavar="PATH", help="save the state reached (with --to-step)"
    )

    view = sub.add_parser("view", help="write a self-contained view.html for a run")
    view.add_argument("run", type=Path, help="run directory")
    view.add_argument("--no-open", action="store_true", help="do not open it in a browser")

    runs = sub.add_parser("runs", help="list runs, or compare two")
    runs.add_argument("--dir", type=Path, default=Path("runs"), help="runs directory")
    runs.add_argument("--diff", nargs=2, type=Path, metavar=("A", "B"), help="compare two runs")

    state = sub.add_parser("state", help="manage start states")
    state_sub = state.add_subparsers(dest="state_command", metavar="action", required=True)
    build = state_sub.add_parser("build", help="build a start state by its scripted route")
    build.add_argument("recipe", help="<game>/<name>, e.g. pokemon_red/bedroom")
    build.add_argument("--rom", type=Path, help=f"ROM path (default: ${ROM_ENV} or roms/<game>.gb)")
    build.add_argument(
        "--emulator", help="emulator type (default: pyboy for Game Boy games, fake for fakes)"
    )
    return parser


def load_assembly(path: Path, overrides: list[str]) -> Assembly:
    raw = load_toml(path)
    problems = apply_overrides(raw, overrides)
    try:
        assembly = assemble(raw)
    except ConfigError as exc:
        raise ConfigError(problems + exc.problems) from exc
    if problems:
        assembly.close()
        raise ConfigError(problems)
    return assembly


def run_assembly(
    assembly: Assembly,
    *,
    console: bool | None = None,
    label: str | None = None,
    group: str | None = None,
    trial: int | None = None,
    run_dir: RunDirectory | None = None,
    manifest: dict | None = None,
    resume: ResumePoint | None = None,
) -> RunResult:
    config = assembly.config
    preflight = getattr(assembly.agent, "preflight", None)
    if preflight is not None:  # e.g. a missing API key: refuse before any run directory exists
        try:
            preflight()
        except AgentError as exc:
            raise ConfigError([f"agent: {exc}"]) from exc
    if run_dir is None:
        run_id = new_run_id(assembly.scenario.id, assembly.agent.identity.get("type", "agent"))
        run_dir = RunDirectory.create(Path(config.trace.dir), run_id)
        manifest = assembly.manifest(run_id, label=label, group=group, trial=trial)
    sinks = [JsonlSink(run_dir.path / "events.jsonl")]
    if config.trace.console if console is None else console:
        sinks.append(ConsoleSink())
    runner = Runner(
        assembly.environment(),
        assembly.agent,
        assembly.scenario,
        assembly.limits,
        rom=assembly.rom,
        start_state=assembly.start_state,
        seed=config.seed,
        run_dir=run_dir,
        sinks=sinks,
        manifest=manifest,
        checkpoint_every=config.trace.checkpoint_every,
        resources=assembly.resources,
        resume=resume,
    )
    return runner.run()


def cmd_run(args: argparse.Namespace) -> int:
    overrides = list(args.overrides) + (["emulator.window=true"] if args.window else [])
    if args.trials < 1:
        raise ConfigError(["--trials must be at least 1"])
    if args.from_run is not None and args.experiment is not None:
        raise ConfigError(["give an experiment file or --from, not both"])
    if args.from_run is None and args.experiment is None:
        raise ConfigError(["give an experiment file, or --from <run>"])

    def build(extra: list[str]) -> tuple[Assembly, str | None]:
        if args.from_run is not None:
            assembly, previous = assembly_from_run(args.from_run, overrides + extra)
            return assembly, args.label or previous.manifest.get("label")
        return load_assembly(args.experiment, overrides + extra), args.label

    group = f"group-{secrets.token_hex(4)}" if args.trials > 1 else None
    base_seed: int | None = None
    for trial in range(args.trials):
        extra = [] if base_seed is None else [f"seed={base_seed + trial}"]
        assembly, label = build(extra)
        if base_seed is None:
            base_seed = assembly.config.seed
        try:
            if group is not None:
                print(f"trial {trial + 1}/{args.trials} (seed {assembly.config.seed}, {group})")
            run_assembly(assembly, label=label, group=group, trial=trial if group else None)
        finally:
            assembly.close()
    return EXIT_OK


def assembly_from_run(path: Path, overrides: list[str]) -> tuple[Assembly, RunRecord]:
    """Assemble the recorded configuration of a run, refusing if its inputs changed."""
    try:
        previous = load_run(path)
    except RunNotFound as exc:
        raise ConfigError([str(exc)]) from exc
    raw = copy.deepcopy(previous.manifest.get("config") or {})
    problems = apply_overrides(raw, overrides)
    if problems:
        raise ConfigError(problems)
    assembly = assemble(raw)
    mismatches = input_changes(previous, assembly)
    recorded_start = (previous.manifest.get("start") or {}).get("sha256")
    current_start = assembly.start_description.get("sha256")
    if recorded_start and recorded_start != current_start:
        mismatches.append(
            f"start state changed: {path} started from {recorded_start}, "
            f"the current state is {current_start}"
        )
    if mismatches:
        assembly.close()
        raise ConfigError(mismatches)
    return assembly, previous


def input_changes(previous: RunRecord, assembly: Assembly) -> list[str]:
    """The ROM and resources a run used, compared with what is configured now."""
    m, path = previous.manifest, previous.path
    changes = []
    if (m.get("rom") or {}).get("sha1") not in (None, assembly.rom_info.sha1):
        changes.append(
            f"ROM changed: {path} used {m['rom']['sha1']}, the configured ROM is "
            f"{assembly.rom_info.sha1}"
        )
    current = {r["id"]: r["sha256"] for r in assembly.resources.records()}
    for recorded in m.get("resources") or []:
        if current.get(recorded["id"]) != recorded["sha256"]:
            changes.append(
                f"resource {recorded['id']!r} changed since {path} "
                f"(recorded {recorded['sha256'][:12]}, now {str(current.get(recorded['id']))[:12]})"
            )
    return changes


def cmd_resume(args: argparse.Namespace) -> int:
    record = _load(args.run)
    m = record.manifest
    if m.get("stop_reason") == "success":
        raise ConfigError([f"{record.path} already ended with success; nothing to resume"])
    checkpoints = sorted((record.path / "checkpoints").glob("*.json"))
    if not checkpoints:
        raise ConfigError([f"{record.path} has no checkpoint to resume from"])
    meta = json.loads(checkpoints[-1].read_text())
    last_step = record.steps[-1]["step"] if record.steps else 0
    if meta["step"] != last_step or "counters" not in meta:
        message = (
            f"the latest checkpoint of {record.path} is at step {meta['step']}, but the run "
            f"recorded {last_step} steps; only a run whose last step was checkpointed "
            "(Ctrl-C, an agent error, or a checkpoint on its final step) can be resumed"
        )
        raise ConfigError([message])
    state = checkpoints[-1].with_suffix(".state").read_bytes()
    agent_file = checkpoints[-1].with_suffix(".agent")
    agent_state = agent_file.read_bytes() if agent_file.is_file() else None

    overrides = list(args.overrides) + (["emulator.window=true"] if args.window else [])
    raw = copy.deepcopy(m.get("config") or {})
    problems = apply_overrides(raw, overrides)
    if problems:
        raise ConfigError(problems)
    assembly = assemble(raw, start_state=(state, {"type": "checkpoint", "step": meta["step"]}))
    try:
        changes = input_changes(record, assembly)
        if changes:
            raise ConfigError(changes)
        if agent_state is None:
            print(
                "warning: the agent saved no state; it resumes from scratch and this run is "
                "no longer comparable with uninterrupted ones",
                file=sys.stderr,
            )
        manifest = dict(m)
        manifest.setdefault("interventions", []).append(
            {
                "type": "resume",
                "time": utc_now(),
                "at_step": meta["step"],
                "checkpoint": f"checkpoints/{checkpoints[-1].stem}",
                "previous_stop_reason": m.get("stop_reason"),
                "agent_state": agent_state is not None,
                "overrides": overrides,
            }
        )
        manifest["config"] = assembly.resolved
        manifest["limits"] = assembly.resolved["limits"]
        print(f"resuming {record.path.name} at step {meta['step']}")
        run_assembly(
            assembly,
            run_dir=RunDirectory(record.path),
            manifest=manifest,
            resume=ResumePoint(state, agent_state, meta),
        )
    finally:
        assembly.close()
    return EXIT_OK


def cmd_check(args: argparse.Namespace) -> int:
    assembly = load_assembly(args.experiment, args.overrides)
    assembly.close()
    a = assembly
    print(f"ok: {a.scenario.id} on {a.emulator.name} {a.emulator.version}")
    print(f"  agent: {dict(a.agent.identity)}")
    print(f"  observation: {', '.join(o.id for o in a.observers)}; actions: {a.actions.id}")
    print(f"  limits: {vars(a.limits)}")
    return EXIT_OK


DEFAULT_EMULATOR = {"gb": "pyboy", "fake": "fake", "grid": "gridworld"}  # by game platform


def cmd_state(args: argparse.Namespace) -> int:
    game_id, _, name = args.recipe.partition("/")
    try:
        game = resolve("game", game_id)()
        emulator_cls = resolve("emulator", args.emulator or DEFAULT_EMULATOR.get(game.platform, ""))
    except UnknownComponent as exc:
        raise ConfigError([str(exc)]) from exc
    recipe = game.state_recipes().get(name)
    if recipe is None:
        known = ", ".join(f"{game_id}/{n}" for n in game.state_recipes()) or "none"
        raise ConfigError([f"unknown state {args.recipe!r} (known: {known})"])
    rom = b""
    if game.rom_required:
        rom_path = args.rom or Path(os.environ.get(ROM_ENV) or f"roms/{game_id}.gb")
        if not rom_path.is_file():
            raise ConfigError([f"ROM not found: {rom_path}; pass --rom or set {ROM_ENV}"])
        rom = rom_path.read_bytes()
    try:
        info = game.identify(rom)
    except ValueError as exc:
        raise ConfigError([f"rom: {exc}"]) from exc
    emulator = emulator_cls()
    try:
        path, digest = build_state(recipe, emulator, rom, info.sha1, game_id)
    finally:
        emulator.close()
    print(f"built {args.recipe}: {path}")
    print(f"sha256 {digest}")
    return EXIT_OK


def _load(path: Path) -> RunRecord:
    try:
        return load_run(path)
    except RunNotFound as exc:
        raise ConfigError([str(exc)]) from exc


def cmd_replay(args: argparse.Namespace) -> int:
    if args.save_state is not None and args.to_step is None:
        raise ConfigError(["--save-state needs --to-step N"])
    record = _load(args.run)
    echo = print if args.window else None
    outcome = replay_run(
        record,
        window=args.window,
        speed=args.speed,
        to_step=args.to_step,
        save_state=args.save_state,
        video=args.video,
        echo=echo,
    )
    if outcome.mismatch is not None:
        step, expected, got = outcome.mismatch
        print(
            f"MISMATCH at step {step}: recorded state {str(expected)[:16]}, "
            f"replayed {str(got)[:16]}",
            file=sys.stderr,
        )
        print(
            "The ROM, emulator version or adapter timing differs from the recorded run, "
            "or its events.jsonl was edited.",
            file=sys.stderr,
        )
        return EXIT_MISMATCH
    print(f"verified {outcome.replayed} steps")
    if outcome.saved_state is not None:
        print(f"saved state: {outcome.saved_state}")
    if outcome.video is not None:
        print(f"video: {outcome.video}")
    return EXIT_OK


def cmd_view(args: argparse.Namespace) -> int:
    out = write_view(_load(args.run))
    print(f"wrote {out}")
    if not args.no_open:
        webbrowser.open(out.resolve().as_uri())
    return EXIT_OK


def cmd_runs(args: argparse.Namespace) -> int:
    if args.diff:
        a, b = (_load(p) for p in args.diff)
        rows = diff_runs(a, b)
        if not rows:
            print("no differences in label, configuration or assistance")
        for key, x, y in rows:
            print(f"{key}: {json.dumps(x)} -> {json.dumps(y)}")
        return EXIT_OK
    records = list(iter_runs(args.dir))
    if not records:
        print(f"no runs in {args.dir}")
    for record in records:
        print(summary_line(record))
    return EXIT_OK


COMMANDS = {
    "run": cmd_run,
    "resume": cmd_resume,
    "check": cmd_check,
    "state": cmd_state,
    "replay": cmd_replay,
    "view": cmd_view,
    "runs": cmd_runs,
}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return EXIT_OK
    try:
        return COMMANDS[args.command](args)
    except ConfigError as exc:
        print("configuration errors:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  - {problem}", file=sys.stderr)
        return EXIT_CONFIG


if __name__ == "__main__":
    sys.exit(main())
