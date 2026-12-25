"""Game-agnostic wrapper around PyBoy: headless, deterministic, never touches save files."""

import io
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pyboy import PyBoy

Button = Literal["a", "b", "start", "select", "up", "down", "left", "right"]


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
