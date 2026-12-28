"""Command-line entry point.

Exit codes: 0 for any orderly stop, 2 for configuration errors, 1 for crashes.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dunsparce.core.config import Assembly, ConfigError, apply_overrides, assemble, load_toml
from dunsparce.core.runner import Runner, RunResult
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
    check = sub.add_parser("check", help="assemble an experiment without running it")
    experiment_args(check)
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
    assembly = load_assembly(args.experiment, args.overrides)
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


COMMANDS = {"run": cmd_run, "check": cmd_check}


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
