"""Controller actions: a bounded sequence of button presses, or waiting."""

from __future__ import annotations

from collections.abc import Sequence

from dunsparce.core.protocols import Emulator
from dunsparce.core.types import Action, ActionSpec

MAX_WAIT_FRAMES = 600


class ControllerActions:
    """`press_buttons(buttons)` presses each button in turn: held for `hold_frames`, then
    released until `press_frames` have passed. `wait(frames)` holds nothing."""

    id = "controller"

    def __init__(
        self,
        buttons: Sequence[str],
        max_sequence: int = 10,
        hold_frames: int = 8,
        press_frames: int = 24,
    ) -> None:
        if max_sequence < 1:
            raise ValueError("max_sequence must be at least 1")
        if not 1 <= hold_frames <= press_frames:
            raise ValueError("need 1 <= hold_frames <= press_frames")
        self.buttons = tuple(buttons)
        self.max_sequence = max_sequence
        self.hold_frames = hold_frames
        self.press_frames = press_frames

    def specs(self) -> Sequence[ActionSpec]:
        return (
            ActionSpec(
                name="press_buttons",
                description=(
                    f"Press up to {self.max_sequence} buttons, one after another. Each press "
                    f"holds the button for {self.hold_frames} frames and takes "
                    f"{self.press_frames} frames in total."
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
                description="Press nothing and let the given number of frames pass.",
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
        if action.name == "wait":
            frames = int(action.args["frames"])
            emu.run(frames)
            return frames
        total = 0
        for button in action.args["buttons"]:
            emu.run(self.hold_frames, (button,))
            emu.run(self.press_frames - self.hold_frames)
            total += self.press_frames
        return total
