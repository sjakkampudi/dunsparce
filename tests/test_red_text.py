import asyncio

import pytest

from dunsparce.emulator import Emulator
from dunsparce.red_memory import COLUMNS, Address, Sprite
from dunsparce.red_text import read_dialogue, settle
from dunsparce.red_view import screen_text, sprite_symbol
from dunsparce.starter import new_game, walk
from dunsparce.tools import press_buttons

OUTSIDE = [("up", 5), ("right", 3), ("down", 5), ("left", 4), ("down", 2)]


class Context:
    """The one part of RunContext that the tools use."""

    def __init__(self, emulator: Emulator):
        self.deps = emulator


def press(emulator, *buttons):
    return asyncio.run(press_buttons(Context(emulator), list(buttons)))[0]


@pytest.fixture
def outside(red):
    """In front of Red's house, with text handling on, as in an agent's run."""
    new_game(red)
    walk(red, *OUTSIDE)
    red.settle = settle
    return red


def test_settle_waits_for_an_open_box_only(emulator):
    memory = emulator.pyboy.memory
    memory[Address.TILE_MAP : Address.TILE_MAP + 360] = [0x7F] * 360
    before = emulator.pyboy.frame_count
    assert not settle(emulator)
    assert emulator.pyboy.frame_count == before
    memory[Address.TILE_MAP + 12 * COLUMNS] = 0x79  # the dialogue box's corner
    assert settle(emulator)
    assert emulator.pyboy.frame_count > before


def test_sprites_are_labelled_by_what_they_are():
    pictures = {"N": 0x03, "P": 0x09, "O": 0x42}  # Oak, a bird, a clipboard
    assert all(sprite_symbol(Sprite(0, 0, p)) == s for s, p in pictures.items())


def test_a_sign_is_read_whole(outside):
    walk(outside, ("left", 2))
    press(outside, "up", "a")
    assert read_dialogue(outside) == "RED's house"
    assert screen_text(outside.pyboy) is None


def test_presses_stop_when_text_appears_and_nothing_is_missed(outside):
    """Oak stops you on the way north. Pressing on would skip what he says."""
    walk(outside, ("right", 5), ("up", 4))
    note = press(outside, *["up"] * 6)
    assert "stopped because text appeared" in note
    assert note.count("up") < 6
    assert (
        screen_text(outside.pyboy) == "Text on screen:\nOAK: Hey! Wait!\nDon't go out!"
    )
