"""N2: closed-loop button sequences and press reports, on the grid-world fake."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from dunsparce.actions.controller import ControllerActions
from dunsparce.cli import main
from dunsparce.core.config import ConfigError, assemble, load_toml
from dunsparce.core.navigation import ActionReport
from dunsparce.core.types import Action
from dunsparce.testing.gridworld import BUTTONS, GridEmulator, GridGame
from dunsparce.tools.runs import load_run

ROOT = Path(__file__).resolve().parents[2]


def setup(**options) -> tuple[GridEmulator, GridGame, ControllerActions]:
    emu, game = GridEmulator(), GridGame()
    emu.load(b"")
    return emu, game, ControllerActions(BUTTONS, nav=game.nav, **options)


def run(
    controller: ControllerActions, emu: GridEmulator, *buttons: str
) -> tuple[int, ActionReport]:
    frames = controller.execute(Action("press_buttons", {"buttons": list(buttons)}), emu)
    assert controller.last_report is not None
    return frames, controller.last_report


def test_stops_at_the_first_blocked_move() -> None:
    emu, _, controller = setup(stop_on_blocked=True, report_presses=True)
    frames, report = run(controller, emu, "UP", "UP", "UP", "UP")
    assert frames == 2 * 24
    assert [p.outcome for p in report.presses] == ["moved", "blocked"]
    assert report.stopped == "blocked" and report.requested == 4
    assert report.describe() == (
        "What each press did: UP moved, UP blocked (did not move). "
        "Stopped after 2 of 4 presses: a move was blocked."
    )


def test_a_turn_into_a_wall_stops_the_sequence() -> None:
    # The grid world, like Red, only turns the player when the way is blocked.
    emu, _, controller = setup(stop_on_blocked=True)
    run(controller, emu, *["DOWN"] * 3)  # over the ledge to (2, 6), facing down
    _, report = run(controller, emu, "UP", "UP", "RIGHT")
    assert [p.outcome for p in report.presses] == ["blocked"]
    assert report.stopped == "blocked"


def test_open_loop_by_default() -> None:
    emu, _, controller = setup()
    frames, report = run(controller, emu, "UP", "UP", "UP", "UP")
    assert frames == 4 * 24 and report.stopped is None and len(report.presses) == 4
    assert controller.assistance == {
        "settle": False,
        "settle_quiet_frames": 0,
        "settle_max_frames": 300,
    }


def test_area_change_stops_the_sequence() -> None:
    emu, game, controller = setup(stop_on_blocked=True)
    run(controller, emu, *["DOWN"] * 3, *["RIGHT"] * 3)  # (5, 6), the door below
    _, report = run(controller, emu, "DOWN", "UP", "UP")
    assert report.stopped == "area_changed" and len(report.presses) == 1
    assert game.nav(emu).position == (1, 3, 3)


def test_starting_a_text_box_stops_but_presses_through_text_are_never_cut() -> None:
    emu, game, controller = setup(stop_on_blocked=True)
    run(controller, emu, "UP", *["RIGHT"] * 4, "DOWN")  # facing the sign at (6, 2)
    _, report = run(controller, emu, "A", "LEFT")  # the sign opens: walking stops
    assert report.stopped == "not_free" and len(report.presses) == 1
    assert not game.nav(emu).free
    _, report = run(controller, emu, "B", "LEFT", "A", "LEFT", "LEFT")  # A closes the text
    assert report.stopped is None and len(report.presses) == 5
    assert [p.outcome for p in report.presses] == [None, None, None, "moved", "moved"]


def test_switches_need_the_navigation_capability(tmp_path: Path) -> None:
    raw = load_toml(ROOT / "experiments" / "fake_random.toml")
    raw["actions"]["stop_on_blocked"] = True
    with pytest.raises(ConfigError) as err:
        assemble(raw)
    assert any("navigation capability" in p for p in err.value.problems)


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def latest(workdir: Path) -> Path:
    return max((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)


CLOSED = ["--set", "actions.stop_on_blocked=true", "--set", "actions.report_presses=true"]


def tool_results(run: Path) -> list[str]:
    out = []
    for line in (run / "agent" / "exchanges.jsonl").read_text().splitlines():
        request = json.loads(line)["request"]
        for part in request[-1]["parts"]:
            if part.get("part_kind") == "tool-return":
                out.append(part["content"])
    return out


def test_the_model_is_told_what_each_press_did(workdir: Path) -> None:
    assert main(["run", "experiments/gridworld_llm_stub.toml", *CLOSED]) == 0
    run = latest(workdir)
    data = json.loads((run / "run.json").read_text())
    assert data["stop_reason"] == "success"
    assert data["assistance"]["action_timing"]["stop_on_blocked"] is True
    results = tool_results(run)
    assert results[0].startswith("What each press did: UP moved, UP blocked")
    assert "Stopped after 2 of 4 presses" in results[0]
    steps = load_run(run).steps
    assert steps[0]["stopped_early"] == "blocked" and len(steps[0]["presses"]) == 2
    assert main(["replay", str(run)]) == 0


def test_without_report_presses_the_result_is_unchanged(workdir: Path) -> None:
    assert main(["run", "experiments/gridworld_llm_stub.toml"]) == 0
    assert set(tool_results(latest(workdir))) == {"Done. The screen below shows the result."}


def test_resumed_run_gets_the_same_report(workdir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dunsparce.agents.llm import LLMAgent

    args = ["run", "experiments/gridworld_llm_stub.toml", *CLOSED]
    assert main(args) == 0
    whole = latest(workdir)
    original, calls = LLMAgent.act, {"n": 0}

    def act(self, obs):
        calls["n"] += 1
        if calls["n"] == 3:
            raise KeyboardInterrupt
        return original(self, obs)

    with monkeypatch.context() as patch:
        patch.setattr(LLMAgent, "act", act)
        assert main(args) == 0
    broken = latest(workdir)
    assert main(["resume", str(broken)]) == 0
    assert tool_results(broken) == tool_results(whole)
    a, b = (json.loads((r / "run.json").read_text()) for r in (whole, broken))
    assert a["final_state_hash"] == b["final_state_hash"]
