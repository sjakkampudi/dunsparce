"""Developer commands: `uv run bootstrap`, `uv run hunt` and `uv run play`."""

import argparse
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

from pyboy import PyBoy

from dunsparce import pokemon_red
from dunsparce.emulator import Emulator
from dunsparce.hunt import attempts, replay
from dunsparce.starter import STARTERS, Starter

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
