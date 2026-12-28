"""Run the emulator contract against every emulator adapter."""

from __future__ import annotations

import pytest

from dunsparce.emulators.pyboy import PyBoyEmulator
from dunsparce.testing import fake, homebrew
from dunsparce.testing.emulator_contract import *  # the contract tests
from dunsparce.testing.emulator_contract import EmulatorUnderTest


def fake_held(emu) -> set[str]:
    mask = emu.read(fake.HELD_MASK)[0]
    return {b for i, b in enumerate(fake.BUTTONS) if mask & (1 << i)}


def homebrew_held(emu) -> set[str]:
    value = emu.read(homebrew.JOYPAD_ADDR)[0]
    return {b for b, bit in homebrew.JOYPAD_BITS.items() if value & (1 << bit)}


SUBJECTS = {
    "fake": EmulatorUnderTest("fake", fake.FakeEmulator, b"", fake_held),
    "pyboy": EmulatorUnderTest(
        "pyboy", PyBoyEmulator, homebrew.build_rom(), homebrew_held, warmup_frames=200
    ),
}


@pytest.fixture(params=sorted(SUBJECTS))
def subject(request: pytest.FixtureRequest) -> EmulatorUnderTest:
    return SUBJECTS[request.param]
