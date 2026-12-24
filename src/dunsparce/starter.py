"""Scripted route from power-on to a starter's nickname prompt in Pokémon Red.

The game adds the starter to the party, asks for a nickname, and only then rolls its DVs.
The prompt is therefore the last point where waiting changes the result.
"""

from collections.abc import Callable
from typing import Literal, get_args

from pyboy import PyBoy

from dunsparce.emulator import Button, Emulator
from dunsparce.pokemon_red import CURRENT_MAP, PLAYER_X, PLAYER_Y, Pokemon, read_state

Starter = Literal["charmander", "squirtle", "bulbasaur"]
STARTERS: tuple[Starter, ...] = get_args(Starter)

REDS_HOUSE_2F = 0x26
OAKS_LAB = 0x28
PARTY_COUNT = 0xD163
PARTY_MON_1_LEVEL = 0xD18C
TEXT_ARROW = 0xEE


def on_window(pyboy: PyBoy, text: str) -> bool:
    """Whether a run of capital letters is drawn in a menu or text box."""
    tiles = [0x80 + ord(letter) - ord("A") for letter in text]
    rows = pyboy.tilemap_window[0:20, 0:18]
    return any(
        row[column : column + len(tiles)] == tiles
        for row in rows
        for column in range(len(row) - len(tiles) + 1)
    )


def position(emulator: Emulator) -> tuple[int, int, int]:
    memory = emulator.pyboy.memory
    return memory[CURRENT_MAP], memory[PLAYER_X], memory[PLAYER_Y]


def press_until(
    emulator: Emulator, button: Button, done: Callable[[], bool], limit: int = 400
) -> None:
    for _ in range(limit):
        if done():
            return
        emulator.press(button)
    raise TimeoutError(f"pressed {button} {limit} times at {position(emulator)}")


def walk(emulator: Emulator, *path: tuple[Button, int]) -> None:
    for direction, tiles in path:
        for _ in range(tiles):
            before = position(emulator)
            # The first press may only turn the player.
            press_until(
                emulator,
                direction,
                lambda before=before: position(emulator) != before,
                limit=20,
            )
            if position(emulator)[0] != before[0]:
                emulator.wait(90)  # map transition, and the step out of a door


def dismiss_text_then_step(emulator: Emulator, direction: Button) -> None:
    """Press B through dialogue of unknown length until the player can walk again."""
    before = position(emulator)
    for _ in range(200):
        emulator.press("b")
        emulator.press(direction)
        if position(emulator) != before:
            return
    raise TimeoutError(f"still in dialogue at {before}")


def new_game(emulator: Emulator) -> None:
    """From power-on to the bedroom, as RED with rival BLUE.
    PyBoy's own start_game() expects Pokémon Blue's name menu and fails on Red."""
    pyboy = emulator.pyboy
    press_until(emulator, "start", lambda: on_window(pyboy, "GAME"))
    emulator.press("a", frames=100)
    for _ in ("player", "rival"):
        press_until(
            emulator, "b", lambda: on_window(pyboy, "JACK") or on_window(pyboy, "JOHN")
        )
        emulator.press("down")
        emulator.press("a", frames=100)
    dismiss_text_then_step(emulator, "right")


def go_to_nickname_prompt(emulator: Emulator, starter: Starter) -> None:
    pyboy = emulator.pyboy
    new_game(emulator)
    walk(emulator, ("up", 5), ("right", 3))  # stairs
    walk(emulator, ("down", 5), ("left", 4), ("down", 2))  # front door
    walk(emulator, ("right", 5), ("up", 5))  # the grass, where Oak stops you
    press_until(emulator, "b", lambda: position(emulator) == (OAKS_LAB, 5, 3))
    dismiss_text_then_step(emulator, "down")
    walk(emulator, ("right", 1 + STARTERS.index(starter)))
    emulator.press("up")
    emulator.press("a")
    press_until(emulator, "b", lambda: on_window(pyboy, "YES"))
    press_until(emulator, "a", lambda: pyboy.memory[PARTY_COUNT] == 1)

    for _ in range(200):
        if on_window(pyboy, "YES"):
            emulator.wait(8)
            return
        # Press only at the arrow: an extra press here could answer the prompt.
        if pyboy.tilemap_window[18, 16] == TEXT_ARROW:
            emulator.press("b")
        emulator.wait(4)
    raise TimeoutError("no nickname prompt")


def decline_nickname(emulator: Emulator) -> Pokemon:
    """Answer the prompt, which rolls the DVs, and return the starter."""
    emulator.press("b")
    for _ in range(60):
        # The level is written after the DVs, so both are final once it is set.
        if emulator.pyboy.memory[PARTY_MON_1_LEVEL]:
            return read_state(emulator.pyboy).party[0]
        emulator.wait(1)
    raise TimeoutError("the starter was never generated")
