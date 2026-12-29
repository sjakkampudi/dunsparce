"""Controller actions: a bounded sequence of button presses, or waiting."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from typing import Any

from dunsparce.core.navigation import NavReader, PressRecord, classify
from dunsparce.core.protocols import Emulator
from dunsparce.core.types import Action, ActionSpec

MAX_WAIT_FRAMES = 600


class ControllerActions:
    """`press_buttons(buttons)` presses each button in turn: held for `hold_frames`, then
    released until `press_frames` have passed. `wait(frames)` holds nothing.

    With `settle_quiet_frames` > 0, every action ends by letting the game run, pressing
    nothing, until no screen not already seen since the action ended has appeared for that
    many frames, or `settle_max_frames` have passed. Text finishes typing, fades and
    scripted walks finish, and the next screenshot shows what a person would wait to see.
    Idle animations (flowers, water, a blinking arrow) cycle through screens already seen,
    so they do not hold it up. It reads only the screen.

    With `nav` (the game's navigation reader, passed by assembly when the game offers it),
    each press is recorded in `last_presses`: the button and, for a move button pressed
    while free, whether the player moved, turned or was blocked. Recording only reads; it
    changes nothing the game does.
    """

    id = "controller"

    def __init__(
        self,
        buttons: Sequence[str],
        max_sequence: int = 10,
        hold_frames: int = 8,
        press_frames: int = 24,
        settle_quiet_frames: int = 0,
        settle_max_frames: int = 300,
        nav: NavReader | None = None,
    ) -> None:
        if max_sequence < 1:
            raise ValueError("max_sequence must be at least 1")
        if not 1 <= hold_frames <= press_frames:
            raise ValueError("need 1 <= hold_frames <= press_frames")
        if settle_quiet_frames < 0 or settle_max_frames < settle_quiet_frames:
            raise ValueError("need 0 <= settle_quiet_frames <= settle_max_frames")
        self.buttons = tuple(buttons)
        self.max_sequence = max_sequence
        self.hold_frames = hold_frames
        self.press_frames = press_frames
        self.settle_quiet_frames = settle_quiet_frames
        self.settle_max_frames = settle_max_frames
        self.nav = nav
        self.last_presses: list[PressRecord] | None = None

    @property
    def assistance(self) -> Mapping[str, Any]:
        """Recorded in run.json: settling changes when the agent gets to look."""
        return {
            "settle": self.settle_quiet_frames > 0,
            "settle_quiet_frames": self.settle_quiet_frames,
            "settle_max_frames": self.settle_max_frames,
        }

    def _settle_note(self) -> str:
        if not self.settle_quiet_frames:
            return ""
        return (
            " Afterwards the game keeps running until the screen has stopped changing "
            f"(at most {self.settle_max_frames} frames), so the next screenshot shows the result."
        )

    def specs(self) -> Sequence[ActionSpec]:
        return (
            ActionSpec(
                name="press_buttons",
                description=(
                    f"Press up to {self.max_sequence} buttons, one after another. Each press "
                    f"holds the button for {self.hold_frames} frames and takes "
                    f"{self.press_frames} frames in total." + self._settle_note()
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "buttons": {
                            "type": "array",
                            "items": {"type": "string", "enum": list(self.buttons)},
                            "minItems": 1,
                            "maxItems": self.max_sequence,
                        }
                    },
                    "required": ["buttons"],
                    "additionalProperties": False,
                },
                level="sequence",
            ),
            ActionSpec(
                name="wait",
                description=(
                    "Press nothing and let the given number of frames pass." + self._settle_note()
                ),
                parameters={
                    "type": "object",
                    "properties": {
                        "frames": {"type": "integer", "minimum": 1, "maximum": MAX_WAIT_FRAMES}
                    },
                    "required": ["frames"],
                    "additionalProperties": False,
                },
                level="raw",
            ),
        )

    def validate(self, action: Action) -> str | None:
        args = dict(action.args)
        if action.name == "press_buttons":
            if set(args) != {"buttons"}:
                return f"press_buttons takes exactly one argument, 'buttons'; got {sorted(args)}"
            buttons = args["buttons"]
            if not isinstance(buttons, list) or not buttons:
                return "buttons must be a non-empty list"
            if len(buttons) > self.max_sequence:
                return f"at most {self.max_sequence} buttons per action; got {len(buttons)}"
            bad = [b for b in buttons if b not in self.buttons]
            if bad:
                return f"unknown buttons {bad}; valid buttons: {', '.join(self.buttons)}"
            return None
        if action.name == "wait":
            if set(args) != {"frames"}:
                return f"wait takes exactly one argument, 'frames'; got {sorted(args)}"
            frames = args["frames"]
            if isinstance(frames, bool) or not isinstance(frames, int):
                return "frames must be an integer"
            if not 1 <= frames <= MAX_WAIT_FRAMES:
                return f"frames must be between 1 and {MAX_WAIT_FRAMES}"
            return None
        return f"unknown action {action.name!r}; valid actions: press_buttons, wait"

    def execute(self, action: Action, emu: Emulator) -> int:
        presses: list[PressRecord] = []
        if action.name == "wait":
            total = int(action.args["frames"])
            emu.run(total)
        else:
            total = 0
            after = self.nav(emu) if self.nav is not None else None
            for button in action.args["buttons"]:
                before = after
                emu.run(self.hold_frames, (button,))
                emu.run(self.press_frames - self.hold_frames)
                total += self.press_frames
                if self.nav is not None:
                    after = self.nav(emu)
                    presses.append(classify(button, before, after))
        self.last_presses = presses if self.nav is not None else None
        return total + self._settle(emu)

    def _settle(self, emu: Emulator) -> int:
        if not self.settle_quiet_frames:
            return 0
        seen = {_screen_digest(emu)}
        quiet = 0
        for frame in range(1, self.settle_max_frames + 1):
            emu.run(1)
            digest = _screen_digest(emu)
            if digest in seen:
                quiet += 1
                if quiet >= self.settle_quiet_frames:
                    return frame
            else:
                seen.add(digest)
                quiet = 0
        return self.settle_max_frames


def _screen_digest(emu: Emulator) -> bytes:
    return hashlib.sha1(emu.screen().tobytes()).digest()
