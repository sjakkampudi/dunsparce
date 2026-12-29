import asyncio

import pytest

from dunsparce.emulator import Emulator
from dunsparce.journal import Journal
from dunsparce.red_memory import COLUMNS, Address, Position, Sprite, battle, position
from dunsparce.red_text import in_control, play_out, settle
from dunsparce.red_view import screen_text, sprite_symbol
from dunsparce.starter import OAKS_LAB, go_to_nickname_prompt, new_game, walk
from dunsparce.tools import press_buttons

OUTSIDE = [("up", 5), ("right", 3), ("down", 5), ("left", 4), ("down", 2)]


class Context:
    """The one part of RunContext that the tools use."""

    def __init__(self, emulator: Emulator):
        self.deps = emulator


def press(emulator, *buttons):
    """What the agent is told, without the view."""
    return asyncio.run(press_buttons(Context(emulator), list(buttons)))[:-1]


def play_as_agent(red):
    red.settle = settle
    red.play_out = play_out
    red.scene = lambda pyboy: position(pyboy).map_id
    red.journal = Journal(remarks=True)
    red.journal.look(red.pyboy)


@pytest.fixture
def outside(red):
    """In front of Red's house, with text handling on, as in an agent's run."""
    new_game(red)
    walk(red, *OUTSIDE)
    play_as_agent(red)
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


def test_a_sign_is_read_whole_and_a_repeat_is_pointed_out(outside):
    walk(outside, ("left", 2))
    assert press(outside, "up", "a")[1:] == ["Dialogue:\nRED's house"]
    assert screen_text(outside.pyboy) is None
    _, _, remark = press(outside, "a")
    assert "read this 2 times" in remark
    assert "x=5 y=5" in remark  # Red's door, on screen all along
    outside.journal = None
    assert len(press(outside, "a")) == 2


def test_checking_for_control_changes_nothing(outside):
    before = outside.snapshot()
    assert in_control(outside)
    assert outside.snapshot() == before


def test_one_press_plays_oaks_whole_scene(outside):
    """From the grass to the lab, with several stretches where the game ignores input.
    Buttons chosen before it must not be pressed after it."""
    walk(outside, ("right", 5), ("up", 4))
    note, said = press(outside, *["up"] * 6)
    assert "stopped because text appeared" in note
    assert note.count("up") < 6
    for line in ("Don't go out!", "come with", "I'm fed up with", "you can have"):
        assert line in said
    assert position(outside.pyboy).map_id == OAKS_LAB
    assert in_control(outside)


def test_questions_are_left_open_and_battles_run_to_the_next_choice(red):
    go_to_nickname_prompt(red, "charmander")
    play_as_agent(red)
    play_out(red)
    assert press(red, "down") == ["Pressed down"]  # same question: not read again
    assert "SQUIRTLE!" in press(red, "a")[1]
    for path in (["down"] * 5, ["left", *["down"] * 5], ["down"] * 5):
        if battle(red.pyboy) == "none":
            press(red, *path)
    assert battle(red.pyboy) == "trainer"
    assert ">FIGHT" in screen_text(red.pyboy)
    note, said = press(red, "a", "a", "a", "a")
    assert note.startswith("Pressed a, a, then stopped")
    assert "CHARMANDER\nused SCRATCH!" in said
    assert ">FIGHT" in screen_text(red.pyboy)


def test_doors_used_from_either_side_are_no_longer_suggested():
    journal = Journal()
    journal.doors[1] = {(3, 3), (9, 9)}
    journal.doors[2] = {(5, 7), (5, 1)}
    journal.travel(Position(1, 3, 4), Position(2, 5, 7))
    assert journal.unopened(1) == "Doors you have seen here but not used: x=9 y=9."
    assert journal.unopened(2) == "Doors you have seen here but not used: x=5 y=1."
    assert journal.unopened(3) is None


def test_the_journal_is_kept_by_turn_and_can_stay_silent(outside):
    journal = outside.journal = Journal()
    walk(outside, ("left", 2))
    for journal.turn in (1, 2):
        assert len(press(outside, "up", "a")) == 2  # no remark
    door = {"turn": 1, "kind": "door", "place": "Pallet Town", "x": 5, "y": 5}
    assert door in journal.entries
    heard = [e for e in journal.entries if e["kind"] == "heard"]
    assert [(e["turn"], e["text"], e["times"]) for e in heard] == [
        (1, "RED's house", 1),
        (2, "RED's house", 2),
    ]
