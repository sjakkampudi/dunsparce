"""Developer commands: `uv run bootstrap` and `uv run play`."""

import argparse
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

from pyboy import PyBoy

from dunsparce import pokemon_red

ROOT = Path(__file__).resolve().parents[2]
ROM_PATH = ROOT / "roms" / "pokemon_red.gb"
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
            raise SystemExit(f"{given} is not the USA/Europe Pokémon Red ROM (SHA-1 mismatch).")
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


def bootstrap() -> None:
    parser = argparse.ArgumentParser(description="Find your Pokémon Red ROM, then run the tests.")
    parser.add_argument("--rom", type=Path, help="path to your ROM, if it isn't found")
    args = parser.parse_args()

    found = install_rom(args.rom, Path.home(), ROM_PATH)
    tests = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT).returncode
    if not found:
        print(
            "\nROM: not found. Dump it from your own cartridge, then run:\n"
            "  uv run bootstrap --rom path/to/red.gb"
        )
    raise SystemExit(tests or not found)


def play() -> None:
    """Play in a window. Z saves an emulator state beside the ROM and X loads it."""
    if not ROM_PATH.exists():
        raise SystemExit("No ROM yet. Run: uv run bootstrap")
    pyboy = PyBoy(str(ROM_PATH))
    while pyboy.tick():
        pass
    pyboy.stop()
