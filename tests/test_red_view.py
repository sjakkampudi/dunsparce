from dunsparce.red_memory import COLUMNS, Address
from dunsparce.red_view import describe_screen
from dunsparce.starter import new_game, on_window, press_until, walk


def test_text_boxes_are_decoded(emulator):
    memory = emulator.pyboy.memory
    memory[Address.TILE_MAP : Address.TILE_MAP + 360] = [0x7F] * 360
    memory[Address.TILE_MAP] = 0x79  # box corner
    line = [0xED, 0x87, 0xA8, 0xE7, 0x7F, 0x8F, 0xBA, 0xF7]
    memory[
        Address.TILE_MAP + COLUMNS + 1 : Address.TILE_MAP + COLUMNS + 1 + len(line)
    ] = line
    assert describe_screen(emulator.pyboy) == "Text on screen:\n>Hi! Pé1"


def test_views_of_the_real_game(red):
    press_until(red, "start", lambda: on_window(red.pyboy, "GAME"))
    assert describe_screen(red.pyboy) == "Text on screen:\n>NEW GAME\nOPTION"


def test_map_of_pallet_town(red):
    """Checked by eye against a screenshot: Red's house and its sign, a girl, a fence."""
    new_game(red)
    walk(red, ("up", 5), ("right", 3), ("down", 5), ("left", 4), ("down", 2))
    assert describe_screen(red.pyboy).splitlines() == [
        "Pallet Town, x=5 y=6, facing down",
        "..........",
        "...####...",
        "...####...",
        "..S#D##...",
        "....@.....",
        "..N.......",
        ".........#",
        "...###S..#",
        ".........#",
    ]
