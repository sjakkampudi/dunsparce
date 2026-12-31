"""The navigation contract, press outcomes and their run summary, on the grid-world fake."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from dunsparce.actions.controller import ControllerActions
from dunsparce.cli import main
from dunsparce.core.navigation import NavState, NavStats, PressRecord, classify, nav_reader
from dunsparce.core.types import Action
from dunsparce.testing.fake import CounterGame
from dunsparce.testing.gridworld import BUTTONS, GridEmulator, GridGame
from dunsparce.tools.runs import load_run

ROOT = Path(__file__).resolve().parents[2]


def grid() -> tuple[GridEmulator, GridGame, ControllerActions]:
    emu, game = GridEmulator(), GridGame()
    emu.load(b"")
    return emu, game, ControllerActions(BUTTONS, nav=game.nav)


def press(controller: ControllerActions, emu: GridEmulator, *buttons: str) -> list[str | None]:
    controller.execute(Action("press_buttons", {"buttons": list(buttons)}), emu)
    assert controller.last_report is not None
    return [p.outcome for p in controller.last_report.presses]


# -- the contract and the grid world ---------------------------------------------------------


def test_nav_reader_finds_the_capability_only_where_offered() -> None:
    assert nav_reader(GridGame()) is not None
    assert nav_reader(CounterGame()) is None


def test_grid_world_state_cells_and_geometry() -> None:
    emu, game, _ = grid()
    state = game.nav(emu)
    assert (state.area, state.x, state.y, state.facing, state.free) == (0, 2, 2, (0, 1), True)
    assert len(state.cells) == 9 * 7
    here = next(c for c in state.cells if (c.x, c.y) == (2, 2))
    wall = next(c for c in state.cells if (c.x, c.y) == (3, 2))
    assert here.kind != wall.kind
    assert here.rect == (4 * 12, 3 * 12, 5 * 12, 4 * 12)  # the player's cell on the screen
    assert len({c.kind for c in state.cells if c.x < 0}) == 1  # outside the area: one kind


def test_moves_walls_turns_ledge_and_door() -> None:
    emu, game, controller = grid()
    assert press(controller, emu, "UP", "UP", "UP") == ["moved", "blocked", "blocked"]
    assert press(controller, emu, "LEFT", "LEFT") == ["moved", "blocked"]
    # Down over the ledge: one press lands two cells further; climbing it is refused.
    assert press(controller, emu, "RIGHT", "DOWN", "DOWN", "DOWN") == ["moved"] * 4
    assert game.nav(emu).position == (0, 2, 4)
    assert press(controller, emu, "DOWN") == ["moved"]
    assert game.nav(emu).position == (0, 2, 6)
    assert press(controller, emu, "UP", "UP") == ["blocked", "blocked"]  # a turn, then a bump
    assert press(controller, emu, *["RIGHT"] * 3, "DOWN") == ["moved"] * 4
    assert game.nav(emu).area == 1
    assert controller.last_report.presses[-1].after == (1, 3, 3)


def test_text_box_presses_have_no_outcome() -> None:
    emu, game, controller = grid()
    # To (6, 1), then face the sign below it: only a turn, so a block.
    outcomes = press(controller, emu, "UP", *["RIGHT"] * 4, "DOWN")
    assert outcomes == ["moved"] * 5 + ["blocked"]
    # A opens the text; the player cannot walk until A closes it.
    assert press(controller, emu, "A", "LEFT", "A", "LEFT") == [None, None, None, "moved"]
    assert game.nav(emu).position == (0, 5, 1)


def test_cells_are_empty_while_not_free() -> None:
    emu, game, controller = grid()
    press(controller, emu, "UP", *["RIGHT"] * 4, "DOWN", "A")
    state = game.nav(emu)
    assert not state.free and state.cells == ()


def test_no_nav_no_records_and_wait_records_nothing() -> None:
    emu = GridEmulator()
    emu.load(b"")
    plain = ControllerActions(BUTTONS)
    plain.execute(Action("press_buttons", {"buttons": ["UP"]}), emu)
    assert plain.last_report is None
    _, _, controller = grid()
    controller.execute(Action("wait", {"frames": 10}), emu)
    assert controller.last_report.presses == ()


def test_recording_does_not_change_the_game() -> None:
    a, b = GridEmulator(), GridEmulator()
    for emu in (a, b):
        emu.load(b"")
    action = Action("press_buttons", {"buttons": ["UP", "UP", "LEFT", "DOWN", "A"]})
    ControllerActions(BUTTONS).execute(action, a)
    ControllerActions(BUTTONS, nav=GridGame().nav).execute(action, b)
    assert a.save_state() == b.save_state()


# -- classification and counts -------------------------------------------------------------------


def state(x: int, y: int, facing=(0, 1), free: bool = True, area: int = 0) -> NavState:
    return NavState(area, x, y, facing, free, moves={"UP": (0, -1), "DOWN": (0, 1)})


def test_classify() -> None:
    assert classify("UP", state(1, 1), state(1, 0)).outcome == "moved"
    assert classify("UP", state(1, 1), state(1, 1, facing=(0, -1))).outcome == "turned"
    # In a game that does not turn in place, a turn without a step was a block.
    still = NavState(0, 1, 1, (0, 1), True, moves={"UP": (0, -1)}, turns_in_place=False)
    turned = NavState(0, 1, 1, (0, -1), True, moves={"UP": (0, -1)}, turns_in_place=False)
    assert classify("UP", still, turned).outcome == "blocked"
    assert NavState.from_json(still.to_json()) == still
    assert "turns_in_place" not in state(1, 1).to_json()  # unchanged when the default
    assert classify("UP", state(1, 1), state(1, 1)).outcome == "blocked"
    assert classify("UP", state(1, 1), state(1, 1, area=2)).outcome == "moved"
    assert classify("UP", state(1, 1, free=False), state(1, 1)).outcome is None
    assert classify("A", state(1, 1), state(1, 1)).outcome is None
    assert classify("UP", None, None) == PressRecord("UP", None, None, None)


def blocked(x: int, button: str = "UP") -> PressRecord:
    return PressRecord(button, "blocked", (0, x, 5), (0, x, 5))


def test_repeats_within_an_action_and_across_decisions() -> None:
    stats = NavStats()
    stats.add_action([blocked(1), blocked(1), blocked(1, "DOWN")])
    stats.add_action([blocked(1), blocked(1), blocked(2)])
    stats.add_action([PressRecord("UP", "moved", (0, 2, 5), (0, 2, 4))])
    assert stats.totals() == {
        "direction_presses": 7,
        "moved": 1,
        "turned": 0,
        "blocked": 6,
        "repeats_within_action": 2,
        "repeats_across_decisions": 1,
        "tiles_visited": 3,
    }
    again = NavStats.from_json(json.loads(json.dumps(stats.to_json())))
    assert again.totals() == stats.totals()
    again.add_action([blocked(2)])
    assert again.totals()["repeats_across_decisions"] == 2


# -- through the runner ---------------------------------------------------------------------------


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def latest(workdir: Path) -> Path:
    return max((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)


def test_scripted_run_reports_presses_and_counts(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run", "experiments/gridworld_scripted.toml"]) == 0
    run = load_run(latest(workdir))
    assert run.manifest["stop_reason"] == "success"
    nav = run.manifest["totals"]["navigation"]
    # The turn into the ledge while climbing back counts as a block: the grid world, like
    # Red, does not turn in place while the way is clear.
    assert (nav["blocked"], nav["repeats_within_action"], nav["repeats_across_decisions"]) == (
        3,
        1,
        0,
    )
    assert nav["turned"] == 0
    first = run.steps[0]["presses"]
    assert [p["outcome"] for p in first] == ["moved", "blocked", "blocked"]
    assert first[0] == {"button": "UP", "outcome": "moved", "before": [0, 2, 2], "after": [0, 2, 1]}
    assert "navigation: 3 blocked presses" in capsys.readouterr().out
    assert main(["replay", str(run.path)]) == 0


def test_games_without_the_contract_record_no_presses(workdir: Path) -> None:
    assert main(["run", "experiments/fake_random.toml", "--set", "limits.steps=5"]) == 0
    run = load_run(latest(workdir))
    assert "navigation" not in run.manifest["totals"]
    assert all("presses" not in step for step in run.steps)


def test_counts_survive_an_interrupted_and_resumed_run(
    workdir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dunsparce.agents.scripted import ScriptedAgent

    args = ["run", "experiments/gridworld_scripted.toml", "--set", "trace.checkpoint_every=1"]
    assert main(args) == 0
    whole = json.loads((latest(workdir) / "run.json").read_text())

    original, calls = ScriptedAgent.act, {"n": 0}

    def act(self, obs):
        calls["n"] += 1
        if calls["n"] == 3:
            raise KeyboardInterrupt
        return original(self, obs)

    with monkeypatch.context() as patch:
        patch.setattr(ScriptedAgent, "act", act)
        assert main(args) == 0
    broken = latest(workdir)
    assert json.loads((broken / "run.json").read_text())["stop_reason"] == "interrupted"
    assert main(["resume", str(broken)]) == 0
    resumed = json.loads((broken / "run.json").read_text())
    assert resumed["stop_reason"] == "success"
    assert resumed["totals"]["navigation"] == whole["totals"]["navigation"]
