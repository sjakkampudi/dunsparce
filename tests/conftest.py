import pytest

from dunsparce.cli import ROM_PATH
from dunsparce.emulator import Emulator

# Copies the A/B/Select/Start bits to 0xC000 and the DIV timer to 0xC001, forever.
PROGRAM = bytes.fromhex("3E10 E000 F000 F000 2F E60F EA00C0 F004 EA01C0 18EB")


@pytest.fixture
def cartridge(tmp_path):
    """A tiny original ROM, so the emulator and tools can be tested without the game.
    Its title makes PyBoy select the Pokémon wrapper."""
    rom = bytearray(32 * 1024)
    rom[0x100:0x104] = bytes.fromhex("00 C35001")  # nop; jp 0x0150
    rom[0x134:0x13F] = b"POKEMON RED"
    rom[0x14D] = -sum(b + 1 for b in rom[0x134:0x14D]) & 0xFF
    rom[0x150 : 0x150 + len(PROGRAM)] = PROGRAM
    path = tmp_path / "test.gb"
    path.write_bytes(rom)
    return path


@pytest.fixture
def emulator(cartridge):
    with Emulator(cartridge) as emulator:
        emulator.wait(400)  # past the boot animation
        yield emulator


@pytest.fixture
def red():
    if not ROM_PATH.exists():
        pytest.skip("no Pokémon Red ROM: run `uv run bootstrap`")
    with Emulator(ROM_PATH) as emulator:
        yield emulator
