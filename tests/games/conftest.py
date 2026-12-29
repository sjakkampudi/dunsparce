from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from dunsparce.games.pokemon_red.game import SUPPORTED_SHA1

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def red_rom_path() -> Path:
    path = Path(os.environ.get("DUNSPARCE_ROM") or ROOT / "roms" / "pokemon_red.gb")
    if not path.is_file():
        pytest.skip(f"Pokémon Red ROM not found at {path}")
    if hashlib.sha1(path.read_bytes()).hexdigest() != SUPPORTED_SHA1:
        pytest.skip(f"{path} is not the supported Pokémon Red ROM")
    return path


@pytest.fixture(scope="session")
def bedroom_state(red_rom_path: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the bedroom state once per session into a temporary states/ root."""
    from dunsparce.core.states import build_state
    from dunsparce.emulators.pyboy import PyBoyEmulator
    from dunsparce.games.pokemon_red.game import PokemonRed
    from dunsparce.games.pokemon_red.states import RECIPES

    root = tmp_path_factory.mktemp("states")
    emu = PyBoyEmulator()
    path, _ = build_state(
        RECIPES["bedroom"], emu, red_rom_path.read_bytes(), SUPPORTED_SHA1, PokemonRed.id, root
    )
    emu.close()
    return path


@pytest.fixture(scope="session")
def route1_state(red_rom_path: Path, bedroom_state: Path) -> Path:
    """Build route1_start once per session, next to the bedroom state."""
    from dunsparce.core.states import build_state
    from dunsparce.emulators.pyboy import PyBoyEmulator
    from dunsparce.games.pokemon_red.game import PokemonRed
    from dunsparce.games.pokemon_red.states import RECIPES

    emu = PyBoyEmulator()
    path, _ = build_state(
        RECIPES["route1_start"],
        emu,
        red_rom_path.read_bytes(),
        SUPPORTED_SHA1,
        PokemonRed.id,
        bedroom_state.parents[1],
    )
    emu.close()
    return path
