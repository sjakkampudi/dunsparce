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


RECIPES = {
    "bedroom": StateRecipe(
        name="bedroom",
        description=(
            "New game as RED with rival BLUE, text speed FAST and battle animations OFF; the "
            "first controllable frame in the bedroom, after the map has faded in."
        ),
        build=build_bedroom,
    )
}
