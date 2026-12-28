from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from _support import INVALID, PRESS_A, PRESS_B, ListAgent, events, make_runner, manifest

from dunsparce.core.types import Action, AgentError, StopReason
from dunsparce.testing.fake import FakeEmulator


def test_success_after_ten_presses(tmp_path: Path) -> None:
    result = make_runner(tmp_path, ListAgent([PRESS_A])).run()
    assert result.stop_reason is StopReason.SUCCESS
    assert result.totals["steps"] == 10
    assert [m.name for m in result.milestones] == ["first_a", "five_a", "ten_a"]
    first = result.milestones[0]
    assert (first.step, first.frame) == (1, 24)


def test_step_limit(tmp_path: Path) -> None:
    result = make_runner(tmp_path, ListAgent([PRESS_B]), steps=3).run()
    assert result.stop_reason is StopReason.STEP_LIMIT
    assert result.totals["steps"] == 3


def test_frame_limit(tmp_path: Path) -> None:
    # Each press is 24 frames; the limit is checked between decisions.
    result = make_runner(tmp_path, ListAgent([PRESS_B]), frames=50).run()
    assert result.stop_reason is StopReason.FRAME_LIMIT
    assert result.totals["frames"] == 72


def test_time_limit(tmp_path: Path) -> None:
    ticks = iter(range(1000))
    result = make_runner(
        tmp_path, ListAgent([PRESS_B]), wall_seconds=4, clock=lambda: float(next(ticks))
    ).run()
    assert result.stop_reason is StopReason.TIME_LIMIT


def test_spend_limit_overshoots_by_at_most_one_decision(tmp_path: Path) -> None:
    agent = ListAgent([PRESS_B], cost=Decimal("0.03"))
    result = make_runner(tmp_path, agent, spend_usd=Decimal("0.10")).run()
    assert result.stop_reason is StopReason.SPEND_LIMIT
    assert result.totals["steps"] == 4
    assert result.totals["cost_usd"] == "0.12"


def test_unknown_cost_with_spend_limit_stops(tmp_path: Path) -> None:
    agent = ListAgent([PRESS_B], cost=None)
    result = make_runner(tmp_path, agent, spend_usd=Decimal(1)).run()
    assert result.stop_reason is StopReason.COST_UNKNOWN
    assert result.totals["steps"] == 1
    assert result.totals["cost_usd"] == "unknown"


def test_unknown_cost_allowed_when_opted_out(tmp_path: Path) -> None:
    agent = ListAgent([PRESS_B], cost=None)
    result = make_runner(
        tmp_path, agent, steps=3, spend_usd=Decimal(1), allow_unknown_cost=True
    ).run()
    assert result.stop_reason is StopReason.STEP_LIMIT
    assert result.totals["cost_usd"] == "unknown"


def test_unknown_cost_without_spend_limit_is_recorded_not_zero(tmp_path: Path) -> None:
    result = make_runner(tmp_path, ListAgent([PRESS_B], cost=None), steps=2).run()
    assert result.stop_reason is StopReason.STEP_LIMIT
    assert manifest(result)["totals"]["cost_usd"] == "unknown"


def test_invalid_action_advances_nothing_and_is_reported(tmp_path: Path) -> None:
    agent = ListAgent([INVALID, PRESS_A, PRESS_B])
    result = make_runner(tmp_path, agent, steps=3).run()
    steps = [e for e in events(result) if e["type"] == "step"]
    assert steps[0]["frames_advanced"] == 0
    assert "unknown buttons ['Z']" in steps[0]["action_error"]
    assert steps[1]["action_error"] is None
    # The rejection reaches the agent on its next observation, and only that one.
    assert agent.observations[1].last_action_error == steps[0]["action_error"]
    assert agent.observations[2].last_action_error is None
    assert result.totals["invalid_actions"] == 1
    assert result.totals["steps"] == 3


def test_consecutive_invalid_limit(tmp_path: Path) -> None:
    agent = ListAgent([INVALID, INVALID, PRESS_B, INVALID])
    result = make_runner(tmp_path, agent, consecutive_invalid=3).run()
    assert result.stop_reason is StopReason.INVALID_ACTIONS
    # Two invalid, one valid resets the streak, then three more invalid.
    assert result.totals["steps"] == 6
    assert result.totals["invalid_actions"] == 5


def test_agent_error_checkpoints_and_stops(tmp_path: Path) -> None:
    agent = ListAgent([PRESS_B, PRESS_B, AgentError("model unavailable")])
    result = make_runner(tmp_path, agent).run()
    assert result.stop_reason is StopReason.AGENT_ERROR
    assert result.totals["steps"] == 2
    assert (result.run_dir / "checkpoints" / "000002.state").exists()
    assert manifest(result)["error"] == "model unavailable"


def test_emulator_error(tmp_path: Path) -> None:
    result = make_runner(tmp_path, ListAgent([PRESS_B]), emulator=FakeEmulator(60)).run()
    assert result.stop_reason is StopReason.EMULATOR_ERROR
    assert "fake emulator failure" in manifest(result)["error"]


def test_interrupt_writes_checkpoint(tmp_path: Path) -> None:
    agent = ListAgent([PRESS_A, PRESS_A, KeyboardInterrupt()])
    result = make_runner(tmp_path, agent).run()
    assert result.stop_reason is StopReason.INTERRUPTED
    ckpt = result.run_dir / "checkpoints"
    assert (ckpt / "000002.state").exists()
    assert (ckpt / "000002.agent").exists()
    assert manifest(result)["stop_reason"] == "interrupted"
    assert events(result)[-1]["type"] == "run_ended"


def test_crash_is_recorded_then_raised(tmp_path: Path) -> None:
    runner = make_runner(tmp_path, ListAgent([PRESS_B, RuntimeError("bug")]))
    with pytest.raises(RuntimeError, match="bug"):
        runner.run()
    data = manifest_from(tmp_path)
    assert data["stop_reason"] is None
    assert "RuntimeError: bug" in data["error"]


def manifest_from(tmp_path: Path) -> dict:
    import json

    return json.loads((tmp_path / "run" / "run.json").read_text())


def test_periodic_checkpoints(tmp_path: Path) -> None:
    result = make_runner(tmp_path, ListAgent([PRESS_B]), steps=7, checkpoint_every=3).run()
    names = sorted(p.name for p in (result.run_dir / "checkpoints").glob("*.state"))
    # Periodic ones, plus a final one at the step limit so the run can be resumed.
    assert names == ["000003.state", "000006.state", "000007.state"]


def test_agent_never_receives_emulator_or_game(tmp_path: Path) -> None:
    agent = ListAgent([PRESS_B])
    make_runner(tmp_path, agent, steps=2).run()
    ctx = agent.ctx
    assert ctx is not None and ctx.goal.startswith("Press the A button")
    assert {s.name for s in ctx.actions} == {"press_buttons", "wait"}
    assert set(agent.observations[0].parts) == {"screen"}
    assert all(p.visibility == "human" for p in agent.observations[0].parts.values())


def test_run_artifacts_and_event_schema(tmp_path: Path) -> None:
    result = make_runner(tmp_path, ListAgent([PRESS_A, PRESS_B]), steps=2).run()
    run = result.run_dir
    assert (run / "start.state").exists()
    assert sorted(p.name for p in (run / "frames").iterdir()) == [
        "000000.png",
        "000001.png",
        "000002.png",
    ]
    evs = events(result)
    assert [e["type"] for e in evs] == [
        "run_started",
        "step",
        "milestone",
        "step",
        "checkpoint",  # final, at the step limit
        "run_ended",
    ]
    step = evs[1]
    assert set(step) >= {
        "type",
        "time",
        "step",
        "frame",
        "frames_advanced",
        "action",
        "action_error",
        "thought",
        "info",
        "usage",
        "totals",
        "screen_hash",
        "state_hash",
        "game_state",
        "observation",
        "frame_ref",
    }
    assert step["action"] == {"name": "press_buttons", "args": {"buttons": ["A"]}}
    assert step["thought"] == "step 1"
    assert (run / step["observation"]["screen"]["ref"]).exists()
    data = manifest(result)
    assert data["stop_reason"] == "step_limit"
    assert data["start_state_sha256"]
    assert data["totals"]["requests"] == 2
    assert data["totals"]["input_tokens"] == 20
    assert data["milestones"] == [{"name": "first_a", "step": 1, "frame": 24}]


def test_unchanged_screen_streak(tmp_path: Path) -> None:
    wait = Action("wait", {"frames": 5})
    result = make_runner(tmp_path, ListAgent([wait]), steps=4).run()
    assert result.totals["longest_unchanged_screen_streak"] == 4


def test_same_actions_give_same_state_hashes(tmp_path: Path) -> None:
    actions = [PRESS_A, Action("wait", {"frames": 7}), PRESS_B]
    a = make_runner(tmp_path / "a", ListAgent(actions), steps=5).run()
    b = make_runner(tmp_path / "b", ListAgent(actions), steps=5).run()
    assert a.step_hashes == b.step_hashes
    assert len(set(a.step_hashes)) == 5


def test_cost_unknown_at_run_time_from_a_cost_reporting_agent(tmp_path: Path) -> None:
    # An agent that normally reports cost meets an unpriced response mid-run.
    agent = ListAgent([PRESS_B], cost=None, reports_cost=True)
    result = make_runner(tmp_path, agent, spend_usd=Decimal(5)).run()
    assert result.stop_reason is StopReason.COST_UNKNOWN
