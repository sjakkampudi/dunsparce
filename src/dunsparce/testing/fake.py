"""Fake components: a deterministic byte-machine emulator and a press-A-n-times game.

They exist to run the whole harness with nothing installed or licensed, and to prove that a
second emulator and game plug in without touching the core.
"""

from __future__ import annotations

import hashlib
import struct
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from dunsparce.core.protocols import MemoryReader
from dunsparce.core.types import Milestone, PowerOn, RomInfo, Scenario, StateFile, StateRecipe

BUTTONS = ("A", "B", "START", "SELECT", "UP", "DOWN", "LEFT", "RIGHT")

# Memory map of the fake machine.
RAM_SIZE = 0x40
FRAME_COUNTER = 0x00  # 4 bytes, little endian
PRESS_COUNTERS = 0x10  # one byte per button, in BUTTONS order, counts rising edges
HELD_MASK = 0x20  # buttons held during the last frame
_STATE_MAGIC = b"FAKE1"


class FakeEmulator:
    """A machine whose whole state is 64 bytes of RAM.

    Each frame increments a frame counter; each button that goes from released to held
    increments that button's press counter. The screen draws the counters.
    """

    name = "fake"
    version = "1"
    platform = "fake"
    buttons = BUTTONS
    capabilities = frozenset({"screen", "memory", "save_state"})

    def __init__(self, fail_after_frames: int | None = None) -> None:
        self.ram = bytearray(RAM_SIZE)
        self.loaded = False
        self.fail_after_frames = fail_after_frames  # test hook for emulator_error

    def load(self, rom: bytes) -> None:
        self.ram = bytearray(RAM_SIZE)
        self.loaded = True

    def run(self, frames: int, held: Collection[str] = ()) -> None:
        if not self.loaded:
            raise RuntimeError("no ROM loaded")
        unknown = set(held) - set(BUTTONS)
        if unknown:
            raise ValueError(f"unknown buttons: {sorted(unknown)}")
        mask = 0
        for i, button in enumerate(BUTTONS):
            if button in held:
                mask |= 1 << i
        for _ in range(frames):
            previous = self.ram[HELD_MASK]
            for i in range(len(BUTTONS)):
                if mask & (1 << i) and not previous & (1 << i):
                    self.ram[PRESS_COUNTERS + i] = (self.ram[PRESS_COUNTERS + i] + 1) % 256
            self.ram[HELD_MASK] = mask
            count = struct.unpack_from("<I", self.ram, FRAME_COUNTER)[0] + 1
            struct.pack_into("<I", self.ram, FRAME_COUNTER, count & 0xFFFFFFFF)
            if self.fail_after_frames is not None and count >= self.fail_after_frames:
                raise RuntimeError("fake emulator failure")

    def screen(self) -> Image.Image:
        image = Image.new("RGB", (160, 144), (224, 248, 208))
        draw = ImageDraw.Draw(image)
        a_count = self.ram[PRESS_COUNTERS]
        draw.text((8, 8), f"A presses: {a_count}", fill=(8, 24, 32))
        draw.rectangle((8, 28, 8 + min(a_count, 36) * 4, 40), fill=(48, 104, 80))
        for i, button in enumerate(BUTTONS[1:], start=1):
            draw.text((8, 48 + 11 * (i - 1)), f"{button}: {self.ram[PRESS_COUNTERS + i]}", fill=0)
        return image

    def read(self, address: int, length: int = 1) -> bytes:
        if address < 0 or address + length > RAM_SIZE:
            raise IndexError(f"address out of range: {address:#x}+{length}")
        return bytes(self.ram[address : address + length])

    def save_state(self) -> bytes:
        return _STATE_MAGIC + bytes(self.ram)

    def load_state(self, state: bytes) -> None:
        if not state.startswith(_STATE_MAGIC) or len(state) != len(_STATE_MAGIC) + RAM_SIZE:
            raise ValueError("not a fake emulator state")
        self.ram = bytearray(state[len(_STATE_MAGIC) :])
        self.loaded = True

    def close(self) -> None:
        pass


class CounterGame:
    """Win by pressing A `target` times."""

    id = "counter"
    platform = "fake"
    rom_required = False
    resources_path: Path | None = Path(__file__).parent / "resources"

    def identify(self, rom: bytes) -> RomInfo:
        return RomInfo(sha1=hashlib.sha1(rom).hexdigest(), title="counter (no ROM)")

    def state(self, emu: MemoryReader) -> dict[str, Any]:
        counts = emu.read(PRESS_COUNTERS, len(BUTTONS))
        return {"a_presses": counts[0], "b_presses": counts[1]}

    def state_recipes(self) -> Mapping[str, StateRecipe]:
        return {
            "three_a": StateRecipe(
                name="three_a",
                description="A pressed three times from power-on.",
                build=_press_a_three_times,
            )
        }

    def scenarios(self) -> Mapping[str, Scenario]:
        milestones = [
            Milestone("first_a", lambda s: s["a_presses"] >= 1),
            Milestone("five_a", lambda s: s["a_presses"] >= 5),
            Milestone("ten_a", lambda s: s["a_presses"] >= 10),
        ]
        return {
            "counter/press_a": Scenario(
                id="counter/press_a",
                game="counter",
                start=PowerOn(),
                goal="Press the A button ten times.",
                milestones=milestones,
                success="ten_a",
                default_limits={"steps": 100},
            ),
            # Exercises the state-file start path with no ROM: build the state first with
            # `dunsparce state build counter/three_a`.
            "counter/from_state": Scenario(
                id="counter/from_state",
                game="counter",
                start=StateFile(Path("states/counter/three_a.state")),
                goal="Press the A button ten times.",
                milestones=milestones,
                success="ten_a",
                default_limits={"steps": 100},
            ),
        }


def _press_a_three_times(emu: FakeEmulator) -> None:
    for _ in range(3):
        emu.run(8, ("A",))
        emu.run(16)
