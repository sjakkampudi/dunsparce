"""Describe Pokémon Red's screen as a short piece of text, instead of a screenshot."""

from pyboy import PyBoy
from pyboy.plugins.game_wrapper_pokemon_gen1_constants import MAPS

from dunsparce import red_memory

BOX_CORNER = 0x79
# Sprite pictures that are not people, from pokered's sprite_constants.asm.
POKEMON = {0x05, 0x09, 0x38, 0x3C, 0x43}  # monster, bird, fairy, Seel, Snorlax
# Poké Ball, fossil, boulder, paper, Pokédex, clipboard, Old Amber
OBJECTS = {0x3D, 0x3E, 0x3F, 0x40, 0x41, 0x42, 0x44, 0x45}
MAP_NAMES = {
    0x00: "Pallet Town",
    0x01: "Viridian City",
    0x0C: "Route 1",
    0x25: "Red's house 1F",
    0x26: "Red's house 2F",
    0x27: "Blue's house",
    0x28: "Oak's lab",
}
PYBOY_MAP_NAMES = {number: name for name, number in MAPS.items()}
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
    return screen_text(pyboy) or describe_map(pyboy)


def screen_text(pyboy: PyBoy) -> str | None:
    """The text on screen, or None if no text box or menu is open."""
    rows = red_memory.screen_tiles(pyboy)
    if not any(BOX_CORNER in row for row in rows):
        return None
    lines = ("".join(CHARACTERS.get(t, " ") for t in row).strip() for row in rows)
    return "Text on screen:\n" + "\n".join(line for line in lines if line)


def map_grid(pyboy: PyBoy) -> list[list[str]]:
    """The 10x9 squares on screen. The player is always in the fifth column and row."""
    _, x, y = red_memory.position(pyboy)
    walkable = pyboy.game_wrapper.game_area_collision()[::2, ::2]
    grid = [["." if square else "#" for square in row] for row in walkable]
    marks = [(warp, "D") for warp in red_memory.warps(pyboy)]
    marks += [(sign, "S") for sign in red_memory.signs(pyboy)]
    marks += [((s.x, s.y), sprite_symbol(s)) for s in red_memory.sprites(pyboy)]
    for (map_x, map_y), symbol in [*marks, ((x, y), "@")]:
        column, row = map_x - x + 4, map_y - y + 4
        if 0 <= column < 10 and 0 <= row < 9:
            grid[row][column] = symbol
    return grid


def sprite_symbol(sprite: red_memory.Sprite) -> str:
    if sprite.picture in POKEMON:
        return "P"
    return "O" if sprite.picture in OBJECTS else "N"


def map_name(map_id: int) -> str:
    if map_id in MAP_NAMES:
        return MAP_NAMES[map_id]
    name = PYBOY_MAP_NAMES.get(map_id)
    return name.replace("_", " ").title() if name else f"map {map_id}"


def describe_map(pyboy: PyBoy) -> str:
    map_id, x, y = red_memory.position(pyboy)
    rows = ["".join(row) for row in map_grid(pyboy)]
    facing = red_memory.facing(pyboy)
    door = ", standing on a D" if (x, y) in red_memory.warps(pyboy) else ""
    return "\n".join([f"{map_name(map_id)}, x={x} y={y}, facing {facing}{door}", *rows])
