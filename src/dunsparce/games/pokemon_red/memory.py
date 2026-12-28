"""Every memory address the Pokémon Red adapter reads. No other module may hold one.

A wrong address does not fail: it returns a plausible wrong number. Each address names its
symbol in the pret/pokered disassembly (wram.asm) and is checked against the real ROM at two
known points by a `rom` test (tests/games/test_pokemon_red_rom.py).
"""

from __future__ import annotations

from dunsparce.core.protocols import MemoryReader

CUR_MAP = 0xD35E  # wCurMap: id of the map the player is on
Y_COORD = 0xD361  # wYCoord: player's tile row on the current map
X_COORD = 0xD362  # wXCoord: player's tile column on the current map
TILE_MAP = 0xC3A0  # wTileMap: the game's 20x18 copy of the screen's tiles, text included

SCREEN_COLUMNS, SCREEN_ROWS = 20, 18

# Map ids (pret/pokered constants/map_constants.asm).
PALLET_TOWN = 0x00
REDS_HOUSE_1F = 0x25
REDS_HOUSE_2F = 0x26


def current_map(emu: MemoryReader) -> int:
    return emu.read(CUR_MAP)[0]


def position(emu: MemoryReader) -> tuple[int, int, int]:
    """(map id, x, y)."""
    return current_map(emu), emu.read(X_COORD)[0], emu.read(Y_COORD)[0]


def screen_text(emu: MemoryReader) -> list[str]:
    """The tile map decoded as text, one string per row. Only capitals, digits and spaces
    are decoded; every other tile becomes '·'. Used by the scripted intro route."""
    tiles = emu.read(TILE_MAP, SCREEN_COLUMNS * SCREEN_ROWS)
    rows = []
    for r in range(SCREEN_ROWS):
        row = tiles[r * SCREEN_COLUMNS : (r + 1) * SCREEN_COLUMNS]
        rows.append("".join(_char(t) for t in row))
    return rows


def _char(tile: int) -> str:
    if 0x80 <= tile <= 0x99:  # charmap.asm: "A" = $80
        return chr(ord("A") + tile - 0x80)
    if 0xF6 <= tile <= 0xFF:  # "0" = $F6
        return chr(ord("0") + tile - 0xF6)
    if tile == 0x7F:  # " "
        return " "
    return "·"
