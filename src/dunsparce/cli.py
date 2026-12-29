"""Developer commands: `uv run bootstrap`, `hunt`, `agent`, `runs`, `evidence` and `play`."""

import argparse
import asyncio
import os
import shutil
import subprocess
import sys
import webbrowser
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path
from typing import get_args

from pyboy import PyBoy
from pydantic_ai.exceptions import ModelHTTPError, UserError

from dunsparce import pokemon_red
from dunsparce.agent import DEFAULT_MODEL, View, play_to_lab, save_run
from dunsparce.emulator import Emulator
from dunsparce.evidence import collect, report
from dunsparce.hunt import attempts, replay
from dunsparce.starter import STARTERS, Starter, new_game
from dunsparce.viewer import write_index

ROOT = Path(__file__).resolve().parents[2]
ROM_PATH = ROOT / "roms" / "pokemon_red.gb"
ARTIFACTS = ROOT / "artifacts"
SEARCH_DIRS = ("Downloads", "Desktop", "Documents", "Games", "ROMs", "roms")
SEARCH_DEPTH = 4


def candidates(home: Path) -> Iterator[Path]:
    """Game Boy files in the usual folders under `home`, without following symlinks."""
    for name in SEARCH_DIRS:
        top = home / name
        for folder, subfolders, files in os.walk(top):
            if len(Path(folder).relative_to(top).parts) >= SEARCH_DEPTH:
                subfolders.clear()
            subfolders[:] = [d for d in subfolders if not d.startswith(".")]
            for file in files:
                if file.lower().endswith((".gb", ".gbc")):
                    yield Path(folder, file)


def install_rom(given: Path | None, home: Path, destination: Path) -> bool:
    """Copy a verified ROM to `destination`. Returns False if none was found."""
    if given:
        if not pokemon_red.is_rom(given):
            raise SystemExit(
                f"{given} is not the USA/Europe Pokémon Red ROM (SHA-1 mismatch)."
            )
        source = given
    elif pokemon_red.is_rom(destination):
        print(f"ROM: ready at {destination}")
        return True
    else:
        print(f"ROM: searching {', '.join(SEARCH_DIRS[:-1])} in {home}")
        source = next((p for p in candidates(home) if pokemon_red.is_rom(p)), None)
        if source is None:
            return False
    destination.parent.mkdir(exist_ok=True)
    if source.resolve() != destination.resolve():
        shutil.copyfile(source, destination)
    print(f"ROM: verified {source}, ready at {destination}")
    return True


def run_module(*args: str) -> int:
    return subprocess.run(
        [sys.executable, "-m", *args], cwd=ROOT, check=False
    ).returncode


def bootstrap() -> None:
    parser = argparse.ArgumentParser(
        description="Install the git hook, find your ROM and run the tests."
    )
    parser.add_argument("--rom", type=Path, help="path to your ROM, if it isn't found")
    args = parser.parse_args()

    found = install_rom(args.rom, Path.home(), ROM_PATH)
    hook = run_module("pre_commit", "install") if (ROOT / ".git").exists() else 0
    tests = run_module("pytest", "-q")
    if not found:
        print(
            "\nROM: not found. Dump it from your own cartridge, then run:\n"
            "  uv run bootstrap --rom path/to/red.gb"
        )
    raise SystemExit(hook or tests or not found)


def require_rom() -> None:
    if not ROM_PATH.exists():
        raise SystemExit("No ROM yet. Run: uv run bootstrap")


def hunt() -> None:
    parser = argparse.ArgumentParser(
        description="Find a starter that would be shiny in Gen 2."
    )
    parser.add_argument("starter", choices=STARTERS)
    parser.add_argument(
        "--wait", type=int, help="replay this wait instead of searching"
    )
    parser.add_argument("--limit", type=int, default=100_000, help="waits to try")
    parser.add_argument("--workers", type=int, default=os.cpu_count())
    args = parser.parse_args()
    require_rom()

    wait = args.wait
    if wait is None:
        wait = search(args.starter, args.limit, args.workers)

    with Emulator(ROM_PATH) as emulator:
        mon = replay(emulator, args.starter, wait)
        if args.wait is None and not mon.shiny:
            raise SystemExit(
                f"wait {wait} did not replay from power-on: got DVs {mon.dvs:04X}"
            )
        emulator.wait(60)
        ARTIFACTS.mkdir(exist_ok=True)
        path = ARTIFACTS / f"{args.starter}_{wait}"
        path.with_suffix(".state").write_bytes(emulator.snapshot())
        path.with_suffix(".png").write_bytes(emulator.screenshot())
    print(
        f"{args.starter}, wait {wait}: DVs {mon.dvs:04X}, {'SHINY' if mon.shiny else 'not shiny'}"
    )
    print(
        f"Replayed from power-on. To play on: uv run play --state {path.with_suffix('.state')}"
    )


def search(starter: Starter, limit: int, workers: int) -> int:
    for wait, mon in attempts(ROM_PATH, starter, limit, workers):
        if mon.shiny:
            return wait
        if wait % 1000 == 999:
            print(f"{wait + 1} tried", flush=True)
    raise SystemExit(
        f"No shiny in {limit} waits. Raise --limit or try another starter."
    )


def agent() -> None:
    parser = argparse.ArgumentParser(
        description="Let a model play from the bedroom to Oak's lab."
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="provider:model")
    parser.add_argument(
        "--view",
        choices=get_args(View),
        default="text",
        help="what it sees: a text map from game memory, or screenshots only",
    )
    parser.add_argument("--max-steps", type=int, default=100, help="model calls")
    parser.add_argument("--max-cost", type=Decimal, default=Decimal(1), help="in USD")
    parser.add_argument(
        "--explore",
        action="store_true",
        help="encourage curiosity, and point out repeated text and unused doors",
    )
    parser.add_argument(
        "--nudges",
        type=int,
        default=0,
        help="times to ask it to go on when it stops playing",
    )
    args = parser.parse_args()
    require_rom()

    with Emulator(ROM_PATH) as emulator:
        new_game(emulator)
        try:
            result = asyncio.run(
                play_to_lab(
                    emulator,
                    args.model,
                    view=args.view,
                    max_steps=args.max_steps,
                    max_cost=args.max_cost,
                    explore=args.explore,
                    nudges=args.nudges,
                )
            )
        except (UserError, ModelHTTPError) as error:
            raise SystemExit(f"Could not run {args.model}: {error}") from error
    folder = new_folder("agent")
    save_run(result, folder)
    write_index(folder.parent)
    usage = result.usage
    cost = "not priced" if usage.cost is None else f"${usage.cost:.3f}"
    print(
        f"\n{'REACHED THE LAB' if result.reached else 'DID NOT REACH THE LAB'}: {result.reason}"
    )
    print(f"{usage.requests} model calls, {usage.tool_calls} tool calls, cost: {cost}")
    print(f"tokens: {usage.input_tokens:,} in, {usage.output_tokens:,} out")
    print(f"Recording: {folder}. To look through it: uv run runs")
    raise SystemExit(not result.reached)


def runs() -> None:
    """Open a page listing every agent run, each with a turn-by-turn replay."""
    parser = argparse.ArgumentParser(description="Look through past agent runs.")
    parser.add_argument("--no-open", action="store_true", help="only write the pages")
    args = parser.parse_args()
    folder = ARTIFACTS / "agent"
    folder.mkdir(parents=True, exist_ok=True)
    index = write_index(folder)
    print(index)
    if not args.no_open:
        webbrowser.open(index.as_uri())


def new_folder(kind: str) -> Path:
    return ARTIFACTS / kind / f"{datetime.now().astimezone():%Y%m%d-%H%M%S}"


def evidence() -> None:
    parser = argparse.ArgumentParser(
        description="Check every memory read against what the game shows."
    )
    parser.add_argument("--doctor", action="store_true", help="only check the setup")
    args = parser.parse_args()
    require_rom()
    if not pokemon_red.is_rom(ROM_PATH):
        raise SystemExit(f"{ROM_PATH} is not the expected ROM. Run: uv run bootstrap")
    print(f"ROM verified, PyBoy {version('pyboy')}")
    if args.doctor:
        return
    folder = new_folder("evidence")
    checks = collect(ROM_PATH, folder)
    print(report(checks))
    print(f"Now look at every screenshot in {folder}")
    raise SystemExit(not all(check.ok for check in checks))


def play() -> None:
    """Play in a window. Z saves an emulator state beside the ROM and X loads it."""
    parser = argparse.ArgumentParser(description="Play Pokémon Red in a window.")
    parser.add_argument("--state", type=Path, help="start from this saved state")
    args = parser.parse_args()
    require_rom()
    pyboy = PyBoy(str(ROM_PATH))
    if args.state:
        with args.state.open("rb") as state:
            pyboy.load_state(state)
    while pyboy.tick():
        pass
    pyboy.stop()
