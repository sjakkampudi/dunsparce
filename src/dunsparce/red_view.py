"""Describe Pokémon Red's screen as a short piece of text, instead of a screenshot."""

from itertools import pairwise

from pyboy import PyBoy

from dunsparce.pokemon_red import CURRENT_MAP, PLAYER_X, PLAYER_Y

# The game's own copy of the screen: 20x18 tiles, including text boxes.
TILE_MAP = 0xC3A0
COLUMNS, ROWS = 20, 18
BOX_CORNER = 0x79
FACING = 0xC109
WARP_COUNT = 0xD3AE
WARPS = 0xD3AF  # y, x, destination warp, destination map
SPRITES_1 = 0xC100  # 16 bytes each: +0 picture, +2 image (0xFF when hidden)
SPRITES_2 = 0xC200  # 16 bytes each: +4 y + 4, +5 x + 4

FACINGS = {0: "down", 4: "up", 8: "left", 12: "right"}
MAP_NAMES = {
    0x00: "Pallet Town",
    0x01: "Viridian City",
    0x0C: "Route 1",
    0x25: "Red's house 1F",
    0x26: "Red's house 2F",
    0x27: "Blue's house",
    0x28: "Oak's lab",
}
CHARACTERS = {
    **{0x80 + i: chr(ord("A") + i) for i in range(26)},
    **{0xA0 + i: chr(ord("a") + i) for i in range(26)},
    **{0xF6 + i: str(i) for i in range(10)},
    **dict(zip(range(0x9A, 0xA0), "():;[]", strict=True)),
    0xBA: "é",
    0xBB: "'d",
    0xBC: "'l",
    0xBD: "'s",
    0xBE: "'t",
    0xBF: "'v",
    0xE0: "'",
    0xE1: "PK",
    0xE2: "MN",
    0xE3: "-",
    0xE4: "'r",
    0xE5: "'m",
    0xE6: "?",
    0xE7: "!",
    0xE8: ".",
    0xED: ">",
    0xEE: "[more]",
    0xF0: "$",
    0xF1: "x",
    0xF3: "/",
    0xF4: ",",
}


def describe_screen(pyboy: PyBoy) -> str:
    tiles = pyboy.memory[TILE_MAP : TILE_MAP + COLUMNS * ROWS]
    edges = range(0, len(tiles) + 1, COLUMNS)
    rows = [tiles[start:end] for start, end in pairwise(edges)]
    if BOX_CORNER in tiles:
        lines = ("".join(CHARACTERS.get(t, " ") for t in row).strip() for row in rows)
        return "Text on screen:\n" + "\n".join(line for line in lines if line)
    return describe_map(pyboy)


def describe_map(pyboy: PyBoy) -> str:
    """The 10x9 squares on screen. The player is always in the fifth column and row."""
    memory = pyboy.memory
    map_id, x, y = memory[CURRENT_MAP], memory[PLAYER_X], memory[PLAYER_Y]
    walkable = pyboy.game_wrapper.game_area_collision()[::2, ::2]
    grid = [["." if square else "#" for square in row] for row in walkable]

    def mark(map_x: int, map_y: int, symbol: str) -> None:
        column, row = map_x - x + 4, map_y - y + 4
        if 0 <= column < 10 and 0 <= row < 9:
            grid[row][column] = symbol

    for i in range(memory[WARP_COUNT]):
        warp_y, warp_x = memory[WARPS + 4 * i], memory[WARPS + 4 * i + 1]
        mark(warp_x, warp_y, "D")
    for offset in range(0x10, 0x100, 0x10):
        if memory[SPRITES_1 + offset] and memory[SPRITES_1 + offset + 2] != 0xFF:
            sprite_y, sprite_x = memory[SPRITES_2 + offset + 4 : SPRITES_2 + offset + 6]
            mark(sprite_x - 4, sprite_y - 4, "N")
    mark(x, y, "@")

    name = MAP_NAMES.get(map_id, f"map {map_id}")
    facing = FACINGS.get(memory[FACING], "unknown")
    return f"{name}, x={x} y={y}, facing {facing}\n" + "\n".join(map("".join, grid))
