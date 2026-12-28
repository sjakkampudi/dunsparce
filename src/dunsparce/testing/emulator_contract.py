"""The emulator contract: properties every `Emulator` adapter must have.

Import the `test_contract_*` functions into a test module and provide a `subject` fixture
returning an `EmulatorUnderTest`. The suite needs no commercial ROM.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from dunsparce.core.protocols import Emulator


@dataclass(frozen=True)
class EmulatorUnderTest:
    name: str
    make: Callable[[], Emulator]  # a new, unloaded instance
    rom: bytes  # a ROM that exposes held buttons in memory
    held: Callable[[Emulator], set[str]]  # decode the buttons the program saw as held
    warmup_frames: int = 0  # frames before the program polls the joypad

    def started(self) -> Emulator:
        emu = self.make()
        emu.load(self.rom)
        if self.warmup_frames:
            emu.run(self.warmup_frames)
        return emu


SCRIPT: list[tuple[int, tuple[str, ...]]] = [
    (8, ("A",)),
    (16, ()),
    (8, ("DOWN", "START")),
    (16, ()),
    (30, ()),
    (8, ("LEFT",)),
    (16, ()),
]


def play(emu: Emulator, script: list[tuple[int, tuple[str, ...]]] = SCRIPT) -> None:
    for frames, held in script:
        emu.run(frames, held)


def state_hash(emu: Emulator) -> str:
    return hashlib.sha256(emu.save_state()).hexdigest()


def screen_bytes(emu: Emulator) -> bytes:
    image = emu.screen()
    return image.mode.encode() + image.tobytes()


def test_contract_declares_identity(subject: EmulatorUnderTest) -> None:
    emu = subject.make()
    assert emu.name and emu.version and emu.platform
    assert {"screen", "memory", "save_state"} <= set(emu.capabilities)
    assert len(set(emu.buttons)) == len(emu.buttons) > 0
    emu.close()


def test_contract_determinism(subject: EmulatorUnderTest) -> None:
    a, b = subject.started(), subject.started()
    play(a)
    play(b)
    assert state_hash(a) == state_hash(b)
    assert screen_bytes(a) == screen_bytes(b)
    a.close()
    b.close()


def test_contract_state_round_trip(subject: EmulatorUnderTest) -> None:
    emu = subject.started()
    start = emu.save_state()
    play(emu)
    expected = state_hash(emu)
    expected_screen = screen_bytes(emu)

    emu.load_state(start)
    assert emu.save_state() == start
    play(emu)
    assert state_hash(emu) == expected

    other = subject.make()
    other.load(subject.rom)
    other.load_state(start)
    play(other)
    assert state_hash(other) == expected
    assert screen_bytes(other) == expected_screen
    emu.close()
    other.close()


def test_contract_screen_and_read_do_not_change_the_future(subject: EmulatorUnderTest) -> None:
    quiet, probed = subject.started(), subject.started()
    for frames, held in SCRIPT:
        quiet.run(frames, held)
        probed.run(frames, held)
        for _ in range(3):
            probed.screen()
            probed.read(0, 16)
            subject.held(probed)
    assert state_hash(quiet) == state_hash(probed)
    quiet.close()
    probed.close()


def test_contract_screen_is_a_copy(subject: EmulatorUnderTest) -> None:
    emu = subject.started()
    image = emu.screen()
    before = image.tobytes()
    emu.run(8, ("A",))
    emu.run(30)
    assert image.tobytes() == before
    assert emu.screen().size == image.size
    emu.close()


def test_contract_held_buttons_reach_the_program(subject: EmulatorUnderTest) -> None:
    emu = subject.started()
    emu.run(10, ("A",))
    assert subject.held(emu) == {"A"}
    emu.run(10)
    assert subject.held(emu) == set()
    emu.run(10, ("DOWN", "START"))
    assert subject.held(emu) == {"DOWN", "START"}
    emu.run(10)
    assert subject.held(emu) == set()
    emu.close()


def test_contract_rejects_unknown_buttons(subject: EmulatorUnderTest) -> None:
    emu = subject.started()
    try:
        emu.run(1, ("TURBO",))
    except ValueError:
        pass
    else:
        raise AssertionError("an unknown button was accepted")
    emu.close()


def test_contract_writes_no_files(
    subject: EmulatorUnderTest, tmp_path: Path, monkeypatch: object
) -> None:
    rom_path = tmp_path / "game.gb"
    rom_path.write_bytes(subject.rom)
    monkeypatch.chdir(tmp_path)  # type: ignore[attr-defined]
    emu = subject.make()
    emu.load(rom_path.read_bytes())
    play(emu)
    state = emu.save_state()
    emu.load_state(state)
    emu.close()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["game.gb"]
