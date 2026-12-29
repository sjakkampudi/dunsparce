"""Scripted input routes that build Pokémon Red start states from power-on.

Every route is deterministic: the same ROM and emulator version give the same bytes. The
routes read memory to know when to move on (they are build tools, not agents, so privileged
reads are fine here).
"""

from __future__ import annotations

import hashlib

from dunsparce.core.protocols import Emulator
from dunsparce.core.types import StateRecipe
from dunsparce.games.pokemon_red import memory

HOLD, PRESS = 8, 24


class RouteError(RuntimeError):
    pass


def _press(emu: Emulator, button: str, frames: int = PRESS) -> None:
    emu.run(HOLD, (button,))
    emu.run(frames - HOLD)


def _shows(emu: Emulator, text: str) -> bool:
    return any(text in row for row in memory.screen_text(emu))


def _press_until(emu: Emulator, button: str, text: str, limit: int) -> None:
    for _ in range(limit):
        if _shows(emu, text):
            return
        _press(emu, button)
    raise RouteError(f"{text!r} never appeared after {limit} presses of {button}")


def _can_move(emu: Emulator) -> bool:
    """Try stepping right and back in a scratch copy of the state; leave the state as it was."""
    saved = emu.save_state()
    before = memory.position(emu)
    _press(emu, "RIGHT")
    _press(emu, "RIGHT")
    moved = memory.position(emu) != before
    emu.load_state(saved)
    return moved


def _wait_for_steady_screen(emu: Emulator, steady_checks: int = 8, limit: int = 100) -> None:
    previous, steady = None, 0
    for _ in range(limit):
        emu.run(4)
        image = emu.screen()
        digest = hashlib.sha256(image.tobytes()).hexdigest()
        steady = steady + 1 if digest == previous else 0
        previous = digest
        if steady >= steady_checks:
            return
    raise RouteError("the screen never settled")


def _set_options(emu: Emulator) -> None:
    """Text speed FAST and battle animations OFF, as any player may choose in OPTION. Less
    time spent typing text and playing animations means fewer screenshots of half-drawn
    screens (design §15)."""
    _press(emu, "DOWN")  # OPTION
    _press(emu, "A", frames=60)
    if not _shows(emu, "TEXT SPEED"):
        raise RouteError("the OPTION screen did not open")
    _press(emu, "LEFT")  # TEXT SPEED: FAST
    _press(emu, "DOWN")
    _press(emu, "RIGHT")  # BATTLE ANIMATION: OFF
    _press(emu, "B", frames=60)  # keep and leave
    value = memory.options(emu)
    fast = value & memory.TEXT_DELAY_MASK == memory.TEXT_DELAY_FAST
    if not fast or not value & (1 << memory.BIT_BATTLE_ANIMATION):
        raise RouteError(f"options not set: wOptions = {value:#010b}")
    if not _shows(emu, "NEW GAME"):
        raise RouteError("did not return to the title menu after OPTION")


def build_bedroom(emu: Emulator) -> None:
    """Power-on to the bedroom as RED, with rival BLUE, on the first controllable frame
    once the map has faded in."""
    _press_until(emu, "START", "NEW GAME", limit=120)
    _set_options(emu)
    _press(emu, "UP")  # back to NEW GAME (a fresh cartridge has no CONTINUE)
    _press(emu, "A", frames=100)
    for _who in ("player", "rival"):
        _press_until(emu, "B", "NEW NAME", limit=300)  # B advances Oak's speech
        _press(emu, "DOWN")  # the first preset name: RED, then BLUE
        _press(emu, "A", frames=100)
    for _ in range(300):
        if _can_move(emu):
            break
        _press(emu, "B")
    else:
        raise RouteError("the player never became controllable")
    _wait_for_steady_screen(emu)
    if memory.current_map(emu) != memory.REDS_HOUSE_2F:
        raise RouteError(f"ended on map {memory.current_map(emu):#x}, not the bedroom")


def _press_while(emu: Emulator, button: str, busy, limit: int, what: str) -> None:
    for _ in range(limit):
        if not busy():
            return
        _press(emu, button)
    raise RouteError(f"{what}: still waiting after {limit} presses of {button}")


def _expect(emu: Emulator, where: tuple[int, int, int], what: str) -> None:
    if memory.position(emu) != where:
        raise RouteError(f"{what}: at {memory.position(emu)}, expected {where}")


def walk_out_of_the_house(emu: Emulator) -> None:
    """Bedroom to the path below Red's front door."""
    for button in ("RIGHT", *["UP"] * 5, *["RIGHT"] * 3):
        _press(emu, button)
    emu.run(60)
    for button in (*["DOWN"] * 5, *["LEFT"] * 4, "DOWN", "DOWN"):
        _press(emu, button)
    emu.run(120)
    _expect(emu, (memory.PALLET_TOWN, 5, 6), "leaving the house")


def walk_until_oak_stops_you(emu: Emulator) -> None:
    """Right to the path north, then up until Oak calls out (his text box opens)."""
    _press_while(emu, "RIGHT", lambda: memory.position(emu)[1] < 10, 10, "walking right")
    _press_while(emu, "UP", lambda: memory.position(emu)[2] > 1, 10, "walking up")


def follow_oak_to_the_lab(emu: Emulator) -> None:
    """Through Oak's speech and his walk into the lab, until the player can walk."""
    _press_while(
        emu, "B", lambda: memory.position(emu) != (memory.OAKS_LAB, 5, 3), 400, "Oak's walk"
    )
    _press_while(emu, "B", lambda: not memory.walking_free(emu), 300, "Oak's speech")
    _expect(emu, (memory.OAKS_LAB, 5, 3), "in the lab")


def choose_the_starter(emu: Emulator) -> None:
    """The first Poké Ball (Charmander); B declines the nickname."""
    _press(emu, "DOWN")
    _press(emu, "RIGHT")
    _press(emu, "UP")  # faces the ball; the table blocks the move
    _expect(emu, (memory.OAKS_LAB, 6, 4), "facing the first ball")
    _press_while(emu, "A", lambda: memory.party_count(emu) == 0, 100, "taking the ball")
    _press_while(
        emu, "B", lambda: not memory.event(emu, memory.EVENT_GOT_STARTER), 60, "the starter"
    )
    _press_while(emu, "B", lambda: not memory.walking_free(emu), 300, "the rival's choice")


def fight_the_rival(emu: Emulator) -> None:
    """Walk towards the exit until the rival challenges, then A through the battle: FIGHT,
    the first move, and every text box. Won or lost, the story goes on."""
    _press(emu, "LEFT")  # around the bookshelves
    _press(emu, "DOWN")
    _press(emu, "DOWN")
    _expect(emu, (memory.OAKS_LAB, 5, 6), "walking to the exit")
    _press_while(emu, "B", lambda: not memory.in_battle(emu), 300, "the rival's challenge")
    _press_while(emu, "A", lambda: memory.in_battle(emu), 600, "the rival battle")
    _press_while(emu, "B", lambda: not memory.walking_free(emu), 300, "after the battle")


def leave_the_lab(emu: Emulator) -> None:
    _press_while(
        emu, "DOWN", lambda: memory.current_map(emu) != memory.PALLET_TOWN, 10, "the lab door"
    )
    for _ in range(300):  # the warp writes the map before the position
        emu.run(4)
        if memory.position(emu) == (memory.PALLET_TOWN, 12, 12) and memory.walking_free(emu):
            break
    else:
        raise RouteError(f"never stood outside the lab: {memory.position(emu)}")
    emu.run(120)  # the fade in; outdoors the screen never stops changing, so wait a fixed time
    _expect(emu, (memory.PALLET_TOWN, 12, 12), "outside the lab")


def build_route1_start(emu: Emulator) -> None:
    """The bedroom route, then: out of the house, stopped by Oak, the starter, the rival
    battle, and out of the lab door into Pallet Town."""
    build_bedroom(emu)
    walk_out_of_the_house(emu)
    walk_until_oak_stops_you(emu)
    follow_oak_to_the_lab(emu)
    choose_the_starter(emu)
    fight_the_rival(emu)
    leave_the_lab(emu)
    if memory.party_count(emu) != 1 or not memory.walking_free(emu):
        raise RouteError("route1_start: expected one Pokémon and a free player")


RECIPES = {
    "bedroom": StateRecipe(
        name="bedroom",
        description=(
            "New game as RED with rival BLUE, text speed FAST and battle animations OFF; the "
            "first controllable frame in the bedroom, after the map has faded in."
        ),
        build=build_bedroom,
    ),
    "route1_start": StateRecipe(
        name="route1_start",
        description=(
            "The bedroom state, then the scripted story start: Charmander chosen (no "
            "nickname), the rival battle fought with A, and out of Oak's lab door; standing "
            "outside the lab in Pallet Town, facing down, free to walk. Route 1 is north."
        ),
        build=build_route1_start,
    ),
}
