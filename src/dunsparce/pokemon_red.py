"""Everything specific to Pokémon Red. Addresses are from the pret/pokered symbol file."""

import hashlib
from pathlib import Path

from pydantic import BaseModel, computed_field
from pyboy import PyBoy

ROM_SHA1 = "ea9bcae617fdf159b045185467ae58b2e4a48b9a"  # USA/Europe, from pret/pokered
ROM_SIZE = 1024 * 1024

IS_IN_BATTLE = 0xD057
CURRENT_MAP = 0xD35E
PLAYER_Y = 0xD361
PLAYER_X = 0xD362

REDS_HOUSE_2F = 0x26


def is_rom(path: Path) -> bool:
    return (
        path.is_file()
        and path.stat().st_size == ROM_SIZE
        and hashlib.sha1(path.read_bytes()).hexdigest() == ROM_SHA1
    )


class Pokemon(BaseModel):
    species_id: int
    level: int
    hp: int
    max_hp: int
    dvs: int

    @computed_field
    @property
    def shiny(self) -> bool:
        """Red shows no shinies. True if these DVs would be shiny once traded to Gen 2:
        Defense, Speed and Special of 10, and Attack of 2, 3, 6, 7, 10, 11, 14 or 15."""
        return self.dvs & 0x2FFF == 0x2AAA


class GameState(BaseModel):
    map_id: int
    x: int
    y: int
    in_battle: bool
    party: list[Pokemon]


def read_state(pyboy: PyBoy) -> GameState:
    return GameState(
        map_id=pyboy.memory[CURRENT_MAP],
        x=pyboy.memory[PLAYER_X],
        y=pyboy.memory[PLAYER_Y],
        in_battle=pyboy.memory[IS_IN_BATTLE] != 0,
        party=[
            Pokemon(
                species_id=mon["species"],
                level=mon["level"],
                hp=mon["hp"],
                max_hp=mon["max_hp"],
                dvs=mon["dvs"],
            )
            for mon in pyboy.game_wrapper.party
        ],
    )
