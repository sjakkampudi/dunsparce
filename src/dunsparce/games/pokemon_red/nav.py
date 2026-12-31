"""Pokémon Red's side of the navigation contract (`dunsparce.core.navigation`).

Localization only: the map id as the area, the player's tile coordinates and facing, and
whether a direction press would be a walking move. A press that only turns the player was
blocked: Red does not turn in place while the way is clear. Visible cells are a re-encoding of the
background picture: a walking tile is 2x2 of the 8x8 tiles in `wTileMap` (which holds no
sprites or animation frames), and its kind is the tileset id plus those four tile ids,
hashed to a short key. No meaning is attached to a kind; nothing here says what can be
walked on.

Geometry, checked by a `rom` test: the visible grid is 10x9 walking tiles of 16x16 pixels,
and the player stands in column 4, row 4 (from 0), so the cell at (c, r) is map tile
(x + c - 4, y + r - 4). Cells of a neighbouring map seen outdoors get coordinates outside
the current map, possibly negative; they are still reported under the current area.
"""

from __future__ import annotations

import hashlib

from dunsparce.core.navigation import NavCell, NavState
from dunsparce.core.protocols import MemoryReader
from dunsparce.games.pokemon_red import memory

TILE = 16  # pixels per walking tile
COLUMNS, ROWS = memory.SCREEN_COLUMNS // 2, memory.SCREEN_ROWS // 2  # 10 x 9 walking tiles
PLAYER_COLUMN, PLAYER_ROW = 4, 4

MOVES = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}
FACING = {
    memory.FACING_DOWN: (0, 1),
    memory.FACING_UP: (0, -1),
    memory.FACING_LEFT: (-1, 0),
    memory.FACING_RIGHT: (1, 0),
}


def kind_key(tileset: int, tiles: bytes) -> str:
    return hashlib.sha1(bytes([tileset]) + tiles).hexdigest()[:8]


def cells(emu: MemoryReader, x: int, y: int) -> tuple[NavCell, ...]:
    tiles = memory.tile_map(emu)
    tileset = memory.tileset(emu)
    width = memory.SCREEN_COLUMNS
    out = []
    for r in range(ROWS):
        for c in range(COLUMNS):
            top = 2 * r * width + 2 * c
            quad = tiles[top : top + 2] + tiles[top + width : top + width + 2]
            out.append(
                NavCell(
                    x=x + c - PLAYER_COLUMN,
                    y=y + r - PLAYER_ROW,
                    kind=kind_key(tileset, quad),
                    rect=(c * TILE, r * TILE, (c + 1) * TILE, (r + 1) * TILE),
                )
            )
    return tuple(out)


def nav(emu: MemoryReader) -> NavState:
    area, x, y = memory.position(emu)
    free = memory.walking_free(emu)
    return NavState(
        area=area,
        x=x,
        y=y,
        facing=FACING.get(memory.facing(emu), (0, 0)),
        free=free,
        cells=cells(emu, x, y) if free else (),
        moves=MOVES,
        # A press steps unless something is in the way; then it only turns the player to
        # face it, with a bump. So a turn without a step is a block.
        turns_in_place=False,
    )
