"""Controller actions: a bounded sequence of button presses, or waiting."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from typing import Any

from dunsparce.core.navigation import ActionReport, NavReader, NavState, PressRecord, classify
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
    each press is recorded in `last_report`: the button and, for a move button pressed
    while free, whether the player moved, turned or was blocked. Recording only reads; it
    changes nothing the game does.

    `stop_on_blocked` makes `press_buttons` closed-loop: the sequence ends at the first move
    button pressed while free that neither moved nor turned the player, and when the area
    changes or walking stops (text, a menu, a battle). After a press that leaves the player
    busy, it first lets up to `busy_grace_frames` frames pass for walking to resume, so a
    move that takes longer than one press (a jump) is not mistaken for an interruption.
    `report_presses` tells the agent what each press did. Both need the game's `nav`.

    `walk = true` adds `walk(buttons)`: up to `max_walk` presses, always closed-loop. It is
    what a routing aid emits (for example the LLM agent's `move_to`); it needs `nav` too.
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
        stop_on_blocked: bool = False,
        report_presses: bool = False,
        busy_grace_frames: int = 30,
        walk: bool = False,
        max_walk: int = 30,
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
        if (stop_on_blocked or report_presses) and nav is None:
            raise ValueError(
                "stop_on_blocked and report_presses need the navigation capability, which "
                "this game does not offer"
            )
        if walk and nav is None:
            raise ValueError("walk needs the navigation capability, which this game does not offer")
        if max_walk < 1:
            raise ValueError("max_walk must be at least 1")
        self.walk = walk
        self.max_walk = max_walk
        if busy_grace_frames < 0:
            raise ValueError("busy_grace_frames must not be negative")
        self.stop_on_blocked = stop_on_blocked
        self.report_presses = report_presses
        self.busy_grace_frames = busy_grace_frames
        self.nav = nav
        self.last_report: ActionReport | None = None

    @property
    def assistance(self) -> Mapping[str, Any]:
        """Recorded in run.json: settling changes when the agent gets to look."""
        out: dict[str, Any] = {
            "settle": self.settle_quiet_frames > 0,
            "settle_quiet_frames": self.settle_quiet_frames,
            "settle_max_frames": self.settle_max_frames,
        }
        if self.stop_on_blocked or self.report_presses:  # absent when off, as before
            out["stop_on_blocked"] = self.stop_on_blocked
            out["report_presses"] = self.report_presses
            if self.stop_on_blocked:
                out["busy_grace_frames"] = self.busy_grace_frames
        if self.walk:
            out["walk"] = {"max_walk": self.max_walk, "closed_loop": True}
            out.setdefault("busy_grace_frames", self.busy_grace_frames)
        return out

    def _settle_note(self) -> str:
        if not self.settle_quiet_frames:
            return ""
        return (
            " Afterwards the game keeps running until the screen has stopped changing "
            f"(at most {self.settle_max_frames} frames), so the next screenshot shows the result."
        )

    def _closed_loop_note(self) -> str:
        if not self.stop_on_blocked:
            return ""
        return (
            " The sequence stops early at a move that is blocked, when you enter a different "
            "area, or when walking is interrupted."
        )

    def specs(self) -> Sequence[ActionSpec]:
        return (*self._base_specs(), *([self._walk_spec()] if self.walk else []))

    def _walk_spec(self) -> ActionSpec:
        return ActionSpec(
            name="walk",
            description=(
                f"Walk by pressing up to {self.max_walk} direction buttons, one after another. "
                "The walk stops early at a move that is blocked, when you enter a different "
                "area, or when walking is interrupted." + self._settle_note()
            ),
            parameters={
                "type": "object",
                "properties": {
                    "buttons": {
                        "type": "array",
                        "items": {"type": "string", "enum": list(self.buttons)},
                        "minItems": 1,
                        "maxItems": self.max_walk,
                    }
                },
                "required": ["buttons"],
                "additionalProperties": False,
            },
            level="sequence",
        )

    def _base_specs(self) -> Sequence[ActionSpec]:
        return (
            ActionSpec(
                name="press_buttons",
                description=(
                    f"Press up to {self.max_sequence} buttons, one after another. Each press "
                    f"holds the button for {self.hold_frames} frames and takes "
                    f"{self.press_frames} frames in total."
                    + self._closed_loop_note()
                    + self._settle_note()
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
        if action.name == "press_buttons" or (action.name == "walk" and self.walk):
            name = action.name
            limit = self.max_sequence if name == "press_buttons" else self.max_walk
            if set(args) != {"buttons"}:
                return f"{name} takes exactly one argument, 'buttons'; got {sorted(args)}"
            buttons = args["buttons"]
            if not isinstance(buttons, list) or not buttons:
                return "buttons must be a non-empty list"
            if len(buttons) > limit:
                return f"at most {limit} buttons per action; got {len(buttons)}"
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
        valid = ", ".join(spec.name for spec in self.specs())
        return f"unknown action {action.name!r}; valid actions: {valid}"

    def execute(self, action: Action, emu: Emulator) -> int:
        self.last_report = None
        if action.name == "wait":
            total = int(action.args["frames"])
            emu.run(total)
            if self.nav is not None:
                self.last_report = ActionReport((), 0, None, self.report_presses)
        else:
            buttons = list(action.args["buttons"])
            closed_loop = self.stop_on_blocked or action.name == "walk"
            total = self._press_sequence(buttons, emu, closed_loop)
        return total + self._settle(emu)

    def _press_sequence(self, buttons: list[str], emu: Emulator, closed_loop: bool) -> int:
        """Press each button in turn; with the game's nav, record what each did and, when
        closed-loop, stop early. Returns the frames advanced."""
        total = 0
        presses: list[PressRecord] = []
        stopped = None
        after = self.nav(emu) if self.nav is not None else None
        for i, button in enumerate(buttons):
            before = after
            emu.run(self.hold_frames, (button,))
            emu.run(self.press_frames - self.hold_frames)
            total += self.press_frames
            if self.nav is None:
                continue
            after = self.nav(emu)
            if closed_loop and _busied(before, after):
                waited, after = self._wait_until_free(emu)
                total += waited
            record = classify(button, before, after)
            presses.append(record)
            if closed_loop and i < len(buttons) - 1:
                stopped = _stop_reason(record, before, after)
                if stopped is not None:
                    break
        if self.nav is not None:
            self.last_report = ActionReport(
                tuple(presses), len(buttons), stopped, self.report_presses
            )
        return total

    def _wait_until_free(self, emu: Emulator) -> tuple[int, NavState | None]:
        assert self.nav is not None
        state = self.nav(emu)
        for frame in range(1, self.busy_grace_frames + 1):
            emu.run(1)
            state = self.nav(emu)
            if state is not None and state.free:
                return frame, state
        return self.busy_grace_frames, state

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


def _busied(before: NavState | None, after: NavState | None) -> bool:
    return before is not None and before.free and after is not None and not after.free


def _stop_reason(record: PressRecord, before: NavState | None, after: NavState | None):
    if record.outcome == "blocked":
        return "blocked"
    if before is not None and after is not None:
        if after.area != before.area:
            return "area_changed"
        if before.free and not after.free:
            return "not_free"
    return None


def _screen_digest(emu: Emulator) -> bytes:
    return hashlib.sha1(emu.screen().tobytes()).digest()
