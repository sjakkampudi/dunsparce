"""Every direct read of Pokémon Red's memory. No other module may use `pyboy.memory`.

A wrong address does not fail: it returns a believable wrong number. So each address here
needs evidence, listed in .claude/skills/verify-dunsparce/features/memory.md, and
`uv run evidence` to regenerate it. Tests enforce both rules.

Addresses are from the pret/pokered symbol file.
"""

from enum import IntEnum
from typing import NamedTuple

from pyboy import PyBoy

COLUMNS, ROWS = 20, 18  # the screen in 8x8 tiles
BATTLES = {0: "none", 1: "wild", 2: "trainer", 0xFF: "lost"}
FACINGS = {0: "down", 4: "up", 8: "left", 12: "right"}


class Address(IntEnum):
    SPRITES_1 = 0xC100  # 16 bytes per sprite: +0 picture, +2 image (0xFF when hidden)
    PLAYER_FACING = 0xC109
    SPRITES_2 = 0xC200  # 16 bytes per sprite: +4 y + 4, +5 x + 4
    TILE_MAP = 0xC3A0  # the game's copy of the screen, including text boxes
    IS_IN_BATTLE = 0xD057
    PARTY_COUNT = 0xD163
    PARTY_MON_1_LEVEL = 0xD18C
    CURRENT_MAP = 0xD35E
    PLAYER_Y = 0xD361
    PLAYER_X = 0xD362
    WARP_COUNT = 0xD3AE
    WARPS = 0xD3AF  # 4 bytes per warp: y, x, destination warp, destination map
    SIGN_COUNT = 0xD4B0
    SIGNS = 0xD4B1  # 2 bytes per sign: y, x


class Position(NamedTuple):
    map_id: int
    x: int
    y: int


def position(pyboy: PyBoy) -> Position:
    memory = pyboy.memory
    return Position(
        memory[Address.CURRENT_MAP], memory[Address.PLAYER_X], memory[Address.PLAYER_Y]
    )


def facing(pyboy: PyBoy) -> str:
    return FACINGS.get(pyboy.memory[Address.PLAYER_FACING], "unknown")


def battle(pyboy: PyBoy) -> str:
    return BATTLES.get(pyboy.memory[Address.IS_IN_BATTLE], "unknown")


def party_count(pyboy: PyBoy) -> int:
    return pyboy.memory[Address.PARTY_COUNT]


def first_level(pyboy: PyBoy) -> int:
    return pyboy.memory[Address.PARTY_MON_1_LEVEL]


def warps(pyboy: PyBoy) -> list[tuple[int, int]]:
    """(x, y) of each door, staircase and exit on the current map."""
    entries = [Address.WARPS + 4 * i for i in range(pyboy.memory[Address.WARP_COUNT])]
    return [(pyboy.memory[entry + 1], pyboy.memory[entry]) for entry in entries]


def signs(pyboy: PyBoy) -> list[tuple[int, int]]:
    """(x, y) of each sign on the current map."""
    entries = [Address.SIGNS + 2 * i for i in range(pyboy.memory[Address.SIGN_COUNT])]
    return [(pyboy.memory[entry + 1], pyboy.memory[entry]) for entry in entries]


class Sprite(NamedTuple):
    x: int
    y: int
    picture: int


def sprites(pyboy: PyBoy) -> list[Sprite]:
    """Each visible person, Pokémon or object, leaving out the player."""
    memory = pyboy.memory
    return [
        Sprite(
            memory[Address.SPRITES_2 + i + 5] - 4,
            memory[Address.SPRITES_2 + i + 4] - 4,
            memory[Address.SPRITES_1 + i],
        )
        for i in range(0x10, 0x100, 0x10)
        if memory[Address.SPRITES_1 + i] and memory[Address.SPRITES_1 + i + 2] != 0xFF
    ]


def screen_tiles(pyboy: PyBoy) -> list[list[int]]:
    tiles = pyboy.memory[Address.TILE_MAP : Address.TILE_MAP + COLUMNS * ROWS]
    return [tiles[row * COLUMNS : (row + 1) * COLUMNS] for row in range(ROWS)]
