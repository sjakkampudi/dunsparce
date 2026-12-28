from __future__ import annotations

import pytest

from dunsparce.actions.controller import ControllerActions
from dunsparce.core.registry import resolve
from dunsparce.core.types import Action
from dunsparce.emulators.pyboy import PyBoyEmulator
from dunsparce.testing.emulator_contract import SCRIPT, play, state_hash
from dunsparce.testing.homebrew import build_rom

ROM = build_rom()


def started(**options) -> PyBoyEmulator:
    emu = PyBoyEmulator(**options)
    emu.load(ROM)
    emu.run(200)
    return emu


def test_window_option_does_not_change_state_hashes() -> None:
    # The window path renders every frame and paces emulation; run it against PyBoy's null
    # window at unlimited speed so the test needs no display and no wall-clock time.
    headless = started()
    windowed = started(window=True, speed=0, window_backend="null")
    assert state_hash(headless) == state_hash(windowed)
    for frames, held in SCRIPT:
        headless.run(frames, held)
        windowed.run(frames, held)
        if not held:  # states are only saved with no button held
            assert state_hash(headless) == state_hash(windowed)
    headless.close()
    windowed.close()


def test_controller_actions_hash_identically_with_window() -> None:
    controller = ControllerActions(PyBoyEmulator.buttons)
    actions = [
        Action("press_buttons", {"buttons": ["A", "DOWN", "DOWN", "START"]}),
        Action("wait", {"frames": 45}),
        Action("press_buttons", {"buttons": ["B"]}),
    ]
    hashes = []
    for options in ({}, {"window": True, "speed": 0, "window_backend": "null"}):
        emu = started(**options)
        hashes.append([(controller.execute(a, emu), state_hash(emu)) for a in actions])
        emu.close()
    assert hashes[0] == hashes[1]


def test_display_is_recorded() -> None:
    assert PyBoyEmulator().display == {"window": False, "speed": 0}
    assert PyBoyEmulator(window=True, speed=2).display == {"window": True, "speed": 2}


def test_save_and_load_refused_while_a_button_is_held() -> None:
    emu = started()
    state = emu.save_state()
    emu.run(8, ("A",))
    with pytest.raises(RuntimeError, match="held"):
        emu.save_state()
    with pytest.raises(RuntimeError, match="held"):
        emu.load_state(state)
    emu.run(16)
    emu.save_state()
    emu.close()


def test_run_rejects_zero_frames_and_needs_a_rom() -> None:
    emu = PyBoyEmulator()
    with pytest.raises(RuntimeError, match="no ROM"):
        emu.run(1)
    emu.load(ROM)
    with pytest.raises(ValueError):
        emu.run(0)
    emu.close()
    emu.close()  # idempotent


def test_bad_speed() -> None:
    with pytest.raises(ValueError):
        PyBoyEmulator(speed=-1)


def test_registered() -> None:
    assert resolve("emulator", "pyboy") is PyBoyEmulator


def test_same_play_differs_from_no_play() -> None:
    # Guards against a contract suite that passes because nothing happens.
    a, b = started(), started()
    play(a)
    assert state_hash(a) != state_hash(b)
    a.close()
    b.close()
