"""PyBoy adapter for the Game Boy.

Facts this adapter relies on (PyBoy 2.9.1, pinned in uv.lock and pinned down by the
emulator contract suite):

- A ROM passed as a file object makes PyBoy neither read nor write `.ram`/`.rtc` files, and
  `stop(save=False)` is required on every exit (with `save=True` it would try to write a
  `.ram` beside a ROM path that does not exist).
- Save states include the screen buffer. Rendering the last frame of every `tick` keeps the
  state hash independent of whether intermediate frames were rendered, so the window option
  (which renders every frame) gives the same hashes as headless runs.
- Inputs are queued and applied on the next tick; held buttons are part of the save state.
  States are therefore only saved and loaded with no button held.
"""

from __future__ import annotations

import importlib.metadata
import io
import logging
import warnings
from collections.abc import Collection, Mapping
from typing import Any

from PIL import Image

BUTTONS = ("A", "B", "START", "SELECT", "UP", "DOWN", "LEFT", "RIGHT")


class PyBoyEmulator:
    name = "pyboy"
    platform = "gb"
    buttons = BUTTONS
    capabilities = frozenset({"screen", "memory", "save_state"})

    def __init__(
        self, window: bool = False, speed: float = 1.0, window_backend: str = "SDL2"
    ) -> None:
        """`window` opens PyBoy's window and paces emulation at `speed` x real time
        (0 = unlimited). `window_backend` exists so tests can exercise the window path
        against PyBoy's null window."""
        if speed < 0:
            raise ValueError("speed must be >= 0 (0 means unlimited)")
        self.window = window
        self.speed = speed
        self.window_backend = window_backend
        self.version = importlib.metadata.version("pyboy")
        self._pyboy: Any = None
        self._held: frozenset[str] = frozenset()

    @property
    def display(self) -> Mapping[str, Any]:
        return {"window": self.window, "speed": self.speed if self.window else 0}

    def load(self, rom: bytes) -> None:
        self.close()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # pysdl2's "using SDL2 binaries" notice
            from pyboy import PyBoy

            logging.getLogger("pyboy").setLevel(logging.ERROR)
            self._pyboy = PyBoy(
                io.BytesIO(rom),
                window=self.window_backend if self.window else "null",
                sound_emulated=False,
                no_input=True,  # keys pressed in the window must not reach the game
                log_level="ERROR",
            )
        self._pyboy.set_emulation_speed(self.speed if self.window else 0)
        self._held = frozenset()

    @property
    def _emu(self) -> Any:
        if self._pyboy is None:
            raise RuntimeError("no ROM loaded")
        return self._pyboy

    def run(self, frames: int, held: Collection[str] = ()) -> None:
        emu = self._emu
        wanted = frozenset(held)
        unknown = wanted - set(BUTTONS)
        if unknown:
            raise ValueError(f"unknown buttons: {sorted(unknown)}")
        if frames < 1:
            raise ValueError("frames must be at least 1")
        for button in self._held - wanted:
            emu.button_release(button.lower())
        for button in wanted - self._held:
            emu.button_press(button.lower())
        self._held = wanted
        if self.window:
            # Render every frame so the window shows motion; the last one is rendered as
            # in headless mode, so state hashes are unchanged.
            for _ in range(frames):
                if not emu.tick(1, True, False):
                    raise RuntimeError("the emulator window was closed")
        elif not emu.tick(frames, True, False):
            raise RuntimeError("the emulator stopped")

    def screen(self) -> Image.Image:
        return self._emu.screen.image.copy()

    def read(self, address: int, length: int = 1) -> bytes:
        if address < 0 or length < 0 or address + length > 0x10000:
            raise IndexError(f"address out of range: {address:#x}+{length}")
        return bytes(self._emu.memory[address : address + length])

    def save_state(self) -> bytes:
        self._require_settled("save")
        buffer = io.BytesIO()
        self._emu.save_state(buffer)
        return buffer.getvalue()

    def load_state(self, state: bytes) -> None:
        self._require_settled("load")
        self._emu.load_state(io.BytesIO(state))

    def _require_settled(self, what: str) -> None:
        if self._held:
            raise RuntimeError(
                f"cannot {what} a state while {sorted(self._held)} are held; "
                "release every button first"
            )

    def close(self) -> None:
        if self._pyboy is not None:
            self._pyboy.stop(save=False)
            self._pyboy = None
