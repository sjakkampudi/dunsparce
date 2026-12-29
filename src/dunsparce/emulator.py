"""Game-agnostic wrapper around PyBoy: headless, deterministic, never touches save files."""

import io
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pyboy import PyBoy

from dunsparce.journal import Journal

Button = Literal["a", "b", "start", "select", "up", "down", "left", "right"]

LOAD_FRAMES = 90
CLOSE_FRAMES = 40


class Emulator:
    def __init__(self, rom: str | Path):
        # Opening from memory stops PyBoy loading or writing a .ram save beside the ROM.
        self.pyboy = PyBoy(
            io.BytesIO(Path(rom).read_bytes()), window="null", sound_emulated=False
        )
        self.pyboy.set_emulation_speed(0)
        self.slots: dict[str, bytes] = {}
        # Describes the current game's screen as text. None: tools return screenshots.
        self.describe: Callable[[PyBoy], str] | None = None
        # Identifies the current scene, so that tools can wait while a new one loads.
        self.scene: Callable[[PyBoy], int] | None = None
        # Waits for text to finish printing, and returns whether a dialogue is open.
        self.settle: Callable[[Emulator], bool] | None = None
        self.dialogue_open = False
        # Runs text and scripted scenes to the next decision, and returns what was said.
        self.play_out: Callable[[Emulator], str] | None = None
        # The question on screen when `play_out` last stopped at a choice.
        self.question: list[str] | None = None
        # Remembers what has been seen, to point out repeats and for the viewer.
        self.journal: Journal | None = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.pyboy.stop(save=False)

    def wait(self, frames: int) -> None:
        # tick(0) returns False even though the emulator is still running.
        if frames and not self.pyboy.tick(frames, False, False):
            raise RuntimeError("emulator quit")

    def press(self, button: Button, hold: int = 8, frames: int = 24) -> None:
        """Hold a button, release it, and let the game react within `frames`."""
        if not 0 < hold < frames:
            raise ValueError("hold must be positive and shorter than frames")
        self.pyboy.button(button, delay=hold)
        self.wait(frames)

    def press_and_load(self, button: Button) -> None:
        """Press a button and wait for what follows: a new scene to load, or text to print.
        Until a scene loads, the game ignores input and its memory mixes two scenes."""
        before = self.scene(self.pyboy) if self.scene else None
        self.press(button)
        if self.scene and self.scene(self.pyboy) != before:
            self.wait(LOAD_FRAMES)
        self.settle_text()

    def settle_text(self) -> None:
        if not self.settle:
            return
        was_open, self.dialogue_open = self.dialogue_open, self.settle(self)
        if was_open and not self.dialogue_open:
            # A conversation can end by moving someone, or lead into the next one.
            self.wait(CLOSE_FRAMES)
            self.dialogue_open = self.settle(self)

    def snapshot(self) -> bytes:
        buffer = io.BytesIO()
        self.pyboy.save_state(buffer)
        return buffer.getvalue()

    def restore(self, state: bytes) -> None:
        self.pyboy.load_state(io.BytesIO(state))

    def screenshot(self) -> bytes:
        """The screen as PNG. PyBoy only draws while ticking, so this runs one frame and
        then undoes it: looking never changes what happens next."""
        state = self.snapshot()
        self.pyboy.tick(1, True, False)
        buffer = io.BytesIO()
        self.pyboy.screen.image.save(buffer, format="PNG")
        self.restore(state)
        return buffer.getvalue()
