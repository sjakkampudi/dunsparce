from __future__ import annotations

import struct

import pytest
from PIL import Image

from dunsparce.actions.controller import ControllerActions
from dunsparce.core.types import Action
from dunsparce.testing.fake import BUTTONS, FRAME_COUNTER, FakeEmulator

PRESS_A = Action("press_buttons", {"buttons": ["A", "A"]})


def frame_count(emu: FakeEmulator) -> int:
    return struct.unpack_from("<I", emu.ram, FRAME_COUNTER)[0]


class Typing(FakeEmulator):
    """A new picture every frame for the first `busy` frames, like text being typed."""

    def __init__(self, busy: int) -> None:
        super().__init__()
        self.busy = busy

    def screen(self) -> Image.Image:
        n = min(frame_count(self), self.busy)
        return Image.new("RGB", (160, 144), (n % 256, n // 256, 0))


class Flowers(Typing):
    """Busy at first, then an idle animation: two pictures, alternating every 21 frames."""

    def screen(self) -> Image.Image:
        n = frame_count(self)
        if n < self.busy:
            return super().screen()
        return Image.new("RGB", (160, 144), (255, 0, (n // 21) % 2))


def test_settling_is_off_by_default() -> None:
    controller = ControllerActions(BUTTONS)
    emu = FakeEmulator()
    emu.load(b"")
    assert controller.execute(PRESS_A, emu) == 48
    assert controller.assistance["settle"] is False


def test_still_screen_settles_after_the_quiet_period() -> None:
    controller = ControllerActions(BUTTONS, settle_quiet_frames=30)
    emu = FakeEmulator()  # its screen only changes when a button is pressed
    emu.load(b"")
    assert controller.execute(PRESS_A, emu) == 48 + 30
    assert frame_count(emu) == 78


def test_settling_waits_for_typing_to_finish() -> None:
    controller = ControllerActions(BUTTONS, settle_quiet_frames=30)
    emu = Typing(busy=150)
    emu.load(b"")
    frames = controller.execute(PRESS_A, emu)
    assert frame_count(emu) == 150 + 30  # the last new picture at 150, then 30 quiet frames
    assert frames == frame_count(emu)


def test_idle_animation_does_not_hold_it_up() -> None:
    controller = ControllerActions(BUTTONS, settle_quiet_frames=30, settle_max_frames=300)
    emu = Flowers(busy=100)
    emu.load(b"")
    controller.execute(PRESS_A, emu)
    # After typing ends both flower pictures appear within 42 frames, then nothing new.
    assert frame_count(emu) < 100 + 42 + 30 + 1


def test_a_screen_that_never_settles_stops_at_the_cap() -> None:
    controller = ControllerActions(BUTTONS, settle_quiet_frames=30, settle_max_frames=120)
    emu = Typing(busy=10_000)
    emu.load(b"")
    assert controller.execute(PRESS_A, emu) == 48 + 120


def test_wait_settles_too_and_descriptions_say_so() -> None:
    controller = ControllerActions(BUTTONS, settle_quiet_frames=30)
    emu = FakeEmulator()
    emu.load(b"")
    assert controller.execute(Action("wait", {"frames": 10}), emu) == 40
    for spec in controller.specs():
        assert "until the screen has stopped changing" in spec.description
    assert controller.assistance == {
        "settle": True,
        "settle_quiet_frames": 30,
        "settle_max_frames": 300,
    }


def test_bad_settle_options() -> None:
    with pytest.raises(ValueError):
        ControllerActions(BUTTONS, settle_quiet_frames=-1)
    with pytest.raises(ValueError):
        ControllerActions(BUTTONS, settle_quiet_frames=50, settle_max_frames=10)
