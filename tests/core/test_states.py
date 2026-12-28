from __future__ import annotations

import json
from pathlib import Path

from dunsparce.core.states import build_state, load_state_file, sidecar_path
from dunsparce.core.types import StateRecipe
from dunsparce.testing.fake import FakeEmulator

RECIPE = StateRecipe(
    "pressed",
    "A pressed three times.",
    lambda emu: [emu.run(4, ("A",)) or emu.run(4) for _ in range(3)],
)


def build(tmp_path: Path) -> Path:
    path, _ = build_state(RECIPE, FakeEmulator(), b"", "rom-sha1", "counter", tmp_path)
    return path


def test_build_writes_state_sidecar_and_picture(tmp_path: Path) -> None:
    path = build(tmp_path)
    assert path == tmp_path / "counter" / "pressed.state"
    sidecar = json.loads(sidecar_path(path).read_text())
    assert sidecar["rom_sha1"] == "rom-sha1"
    assert sidecar["emulator"] == {"name": "fake", "version": "1"}
    assert sidecar["made_by"] == "dunsparce state build counter/pressed"
    assert path.with_suffix(".png").exists()


def test_build_is_deterministic(tmp_path: Path) -> None:
    a = build(tmp_path / "a").read_bytes()
    b = build(tmp_path / "b").read_bytes()
    assert a == b


def test_load_checks_the_sidecar(tmp_path: Path) -> None:
    path = build(tmp_path)
    loaded, problems = load_state_file(path, "rom-sha1", FakeEmulator())
    assert loaded is not None and problems == []

    _, problems = load_state_file(path, "other-rom", FakeEmulator())
    assert any("was made from ROM rom-sha1" in p for p in problems)

    newer = FakeEmulator()
    newer.version = "2"
    _, problems = load_state_file(path, "rom-sha1", newer)
    assert any("was made with fake 1, not fake 2" in p for p in problems)

    path.write_bytes(path.read_bytes() + b"x")
    _, problems = load_state_file(path, "rom-sha1", FakeEmulator())
    assert any("does not match the hash" in p for p in problems)


def test_missing_state_and_sidecar(tmp_path: Path) -> None:
    loaded, problems = load_state_file(tmp_path / "nope.state", "x", FakeEmulator())
    assert loaded is None and "start state not found" in problems[0]
    path = build(tmp_path)
    sidecar_path(path).unlink()
    loaded, problems = load_state_file(path, "rom-sha1", FakeEmulator())
    assert loaded is None and "has no sidecar" in problems[0]
