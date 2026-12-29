"""N4: coordinates drawn on the screenshot, on the grid-world fake (no ROM)."""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from dunsparce.cli import main
from dunsparce.core.config import ConfigError, assemble, load_toml
from dunsparce.observations.screen import ScreenObservation, grid_labels
from dunsparce.testing.gridworld import GridEmulator, GridGame

ROOT = Path(__file__).resolve().parents[2]
STUB = "experiments/gridworld_llm_stub.toml"


def emulator(*buttons: str) -> GridEmulator:
    emu = GridEmulator()
    emu.load(b"")
    for button in buttons:
        emu.run(1, held=[button])
        emu.run(1)
    return emu


def picture(observer: ScreenObservation, emu: GridEmulator) -> Image.Image:
    part = observer.observe(emu, GridGame())["screen"]
    return Image.open(io.BytesIO(part.data)).convert("RGB")


@pytest.mark.parametrize("buttons", [(), ("RIGHT", "RIGHT"), ("DOWN", "DOWN", "DOWN", "DOWN")])
def test_the_labels_over_the_players_column_and_row_name_the_players_x_and_y(
    buttons: tuple[str, ...],
) -> None:
    emu = emulator(*buttons)
    state = GridGame().nav(emu)
    scale = 3
    (me,) = [c for c in state.cells if (c.x, c.y) == (state.x, state.y)]
    left, top, right, bottom = (v * scale for v in me.rect)
    labels = grid_labels(state, scale)
    (over,) = [lb for lb in labels if lb.axis == "x" and lb.cell[0] == left]
    (beside,) = [lb for lb in labels if lb.axis == "y" and lb.cell[1] == top]
    assert over.text == str(state.x)
    assert beside.text == str(state.y)
    # Each label sits inside the cell it names: along the top edge and the left edge.
    assert left <= over.box[0] and over.box[2] <= right and over.box[1] == 0
    assert top <= beside.box[1] and beside.box[3] <= bottom and beside.box[0] == 0
    # One label per visible column and per visible row.
    assert sorted(int(lb.text) for lb in labels if lb.axis == "x") == sorted(
        {c.x for c in state.cells}
    )
    assert sorted(int(lb.text) for lb in labels if lb.axis == "y") == sorted(
        {c.y for c in state.cells}
    )


def test_the_grid_is_drawn_only_while_free_and_never_when_off() -> None:
    plain, grid = ScreenObservation(scale=3), ScreenObservation(scale=3, grid=True)
    emu = emulator()
    off = picture(plain, emu)
    on = picture(grid, emu)
    assert off.size == on.size
    changed = ImageChops.difference(off, on).getbbox()
    assert changed is not None and changed[:2] == (0, 0)  # labels start at the corner

    # Face the sign and open its text box: no longer free, so nothing is drawn.
    sign = emulator("UP", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "DOWN", "A")  # the sign is below
    assert not GridGame().nav(sign).free
    assert ImageChops.difference(picture(plain, sign), picture(grid, sign)).getbbox() is None

    # The switch off keeps the old bytes exactly.
    old = plain.observe(emu, GridGame())["screen"].data
    assert ScreenObservation(scale=3, grid=False).observe(emu, GridGame())["screen"].data == old


def test_the_grid_needs_the_navigation_capability() -> None:
    assert "navigation" in ScreenObservation(grid=True).requires
    assert ScreenObservation().requires == frozenset({"screen"})
    with pytest.raises(ValueError):
        ScreenObservation(scale=0, grid=True)


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_a_game_without_the_contract_cannot_have_the_grid(workdir: Path) -> None:
    (workdir / "experiments" / "counter_grid.toml").write_text(
        'scenario = "counter/press_a"\n[emulator]\ntype = "fake"\n'
        '[observation]\nparts = ["screen"]\nscreen = { grid = true }\n'
        '[actions]\ntype = "controller"\n[agent]\ntype = "random"\n[limits]\nsteps = 2\n'
    )
    with pytest.raises(ConfigError, match="navigation capability"):
        assemble(load_toml(workdir / "experiments" / "counter_grid.toml"))


def test_a_run_with_the_grid_records_it_and_draws_it(workdir: Path) -> None:
    assert main(["run", STUB]) == 0
    assert main(["run", STUB, "--set", "observation.screen.grid=true"]) == 0
    plain, grid = sorted((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)
    plain_manifest = json.loads((plain / "run.json").read_text())
    grid_manifest = json.loads((grid / "run.json").read_text())
    assert "observation_aids" not in plain_manifest["assistance"]
    assert grid_manifest["assistance"]["observation_aids"] == {"screen": {"grid": True}}
    # The raw frames are the same; what the model was shown differs.
    for frame in (plain / "frames").iterdir():
        assert frame.read_bytes() == (grid / "frames" / frame.name).read_bytes()
    shown_plain = {p.read_bytes() for p in (plain / "observations").iterdir()}
    shown_grid = {p.read_bytes() for p in (grid / "observations").iterdir()}
    assert shown_plain.isdisjoint(shown_grid)
