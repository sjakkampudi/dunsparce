"""Command-line entry point.

Exit codes: 0 for any orderly stop, 2 for configuration errors, 1 for crashes.
"""

from __future__ import annotations

import argparse
import os
import sys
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
from dunsparce.core.runner import Runner, RunResult
from dunsparce.core.states import build_state
from dunsparce.core.trace import ConsoleSink, JsonlSink, RunDirectory, new_run_id

EXIT_OK, EXIT_CRASH, EXIT_CONFIG = 0, 1, 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dunsparce", description="Run and inspect autonomous gameplay experiments."
    )
    sub = parser.add_subparsers(dest="command", metavar="command")

    def experiment_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("experiment", type=Path, help="experiment TOML file")
        p.add_argument(
            "--set",
            dest="overrides",
            action="append",
            default=[],
            metavar="KEY=VALUE",
            help="override a configuration key, e.g. limits.steps=20 (repeatable)",
        )

    run = sub.add_parser("run", help="run an experiment")
    experiment_args(run)
    run.add_argument(
        "--window",
        action="store_true",
        help="show the game while the agent plays (same as --set emulator.window=true)",
    )
    check = sub.add_parser("check", help="assemble an experiment without running it")
    experiment_args(check)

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


def run_assembly(assembly: Assembly, *, console: bool | None = None) -> RunResult:
    config = assembly.config
    run_id = new_run_id(assembly.scenario.id, assembly.agent.identity.get("type", "agent"))
    run_dir = RunDirectory.create(Path(config.trace.dir), run_id)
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
        manifest=assembly.manifest(run_id),
        checkpoint_every=config.trace.checkpoint_every,
    )
    return runner.run()


def cmd_run(args: argparse.Namespace) -> int:
    overrides = list(args.overrides) + (["emulator.window=true"] if args.window else [])
    assembly = load_assembly(args.experiment, overrides)
    try:
        run_assembly(assembly)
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


DEFAULT_EMULATOR = {"gb": "pyboy", "fake": "fake"}  # by game platform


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


COMMANDS = {"run": cmd_run, "check": cmd_check, "state": cmd_state}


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
