"""dunsparce resume: an interrupted run, resumed, matches an uninterrupted one."""

from __future__ import annotations

import json
import os
import shutil
import signal
from pathlib import Path

import pytest

from dunsparce.agents.random import RandomAgent
from dunsparce.agents.scripted import ScriptedAgent
from dunsparce.cli import main
from dunsparce.testing.fake import FakeEmulator
from dunsparce.tools.runs import load_run

ROOT = Path(__file__).resolve().parents[1]

# A long script that never presses A ten times, so the run ends on its step limit.
SCRIPT = "\n".join(
    f'[[agent.script]]\naction = "press_buttons"\nargs = {{ buttons = {json.dumps(b)} }}\n'
    f'thought = "move {i}"\n'
    for i, b in enumerate([["B", "UP"], ["A"], ["LEFT", "LEFT", "B"], ["START"], ["Z"]] * 8)
)
EXPERIMENT = f"""
scenario = "counter/press_a"
[emulator]
type = "fake"
[actions]
type = "controller"
[agent]
type = "scripted"
{SCRIPT}
[limits]
steps = 40
consecutive_invalid = 40
[trace]
checkpoint_every = 7
"""


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    (tmp_path / "experiments" / "long_scripted.toml").write_text(EXPERIMENT)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def new_run(workdir: Path, *args: str) -> Path:
    before = set((workdir / "runs").iterdir()) if (workdir / "runs").exists() else set()
    assert main(["run", *args]) == 0
    (run,) = set((workdir / "runs").iterdir()) - before
    return run


def interrupt_on_call(n: int, monkeypatch: pytest.MonkeyPatch, cls=ScriptedAgent) -> None:
    original = cls.act
    calls = {"n": 0}

    def act(self, obs):
        calls["n"] += 1
        if calls["n"] == n:
            raise KeyboardInterrupt
        return original(self, obs)

    monkeypatch.setattr(cls, "act", act)


def comparable_totals(manifest: dict) -> dict:
    return {k: v for k, v in manifest["totals"].items() if k != "wall_seconds"}


def step_hashes(run: Path) -> list[str]:
    return [e["state_hash"] for e in load_run(run).steps]


def test_interrupted_and_resumed_matches_uninterrupted(
    workdir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    whole = new_run(workdir, "experiments/long_scripted.toml")

    interrupt_on_call(18, monkeypatch)  # Ctrl-C while the agent decides step 18
    broken = new_run(workdir, "experiments/long_scripted.toml")
    data = load_run(broken).manifest
    assert data["stop_reason"] == "interrupted" and data["totals"]["steps"] == 17
    monkeypatch.undo()
    monkeypatch.chdir(workdir)

    assert main(["resume", str(broken)]) == 0
    resumed, original = load_run(broken).manifest, load_run(whole).manifest
    assert resumed["stop_reason"] == original["stop_reason"] == "step_limit"
    assert comparable_totals(resumed) == comparable_totals(original)
    assert resumed["final_state_hash"] == original["final_state_hash"]
    assert resumed["milestones"] == original["milestones"]
    assert step_hashes(broken) == step_hashes(whole)
    assert [e["thought"] for e in load_run(broken).steps] == [
        e["thought"] for e in load_run(whole).steps
    ]
    (intervention,) = resumed["interventions"]
    assert intervention["type"] == "resume" and intervention["at_step"] == 17
    assert intervention["previous_stop_reason"] == "interrupted"
    assert intervention["agent_state"] is True
    # The resumed run replays from its start state like any other.
    capsys.readouterr()
    assert main(["replay", str(broken)]) == 0
    assert "verified 40 steps" in capsys.readouterr().out


def test_resume_after_a_limit_with_a_higher_limit(workdir: Path) -> None:
    short = new_run(workdir, "experiments/long_scripted.toml", "--set", "limits.steps=12")
    assert load_run(short).manifest["stop_reason"] == "step_limit"
    assert main(["resume", str(short), "--set", "limits.steps=40"]) == 0
    whole = new_run(workdir, "experiments/long_scripted.toml")
    assert step_hashes(short) == step_hashes(whole)
    m = load_run(short).manifest
    assert m["limits"]["steps"] == 40
    assert m["interventions"][0]["overrides"] == ["limits.steps=40"]


def test_held_ctrl_c_finishes_and_records_the_step(
    workdir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Ctrl-C that arrives while the emulator is mid-action waits for the step to end."""
    original = FakeEmulator.run
    sent = {"done": False}

    def run(self, frames, held=()):
        if held and not sent["done"] and self.ram[0x10 + 1] >= 3:  # mid-way, B held
            sent["done"] = True
            os.kill(os.getpid(), signal.SIGINT)
        return original(self, frames, held)

    monkeypatch.setattr(FakeEmulator, "run", run)
    run_dir = new_run(workdir, "experiments/long_scripted.toml")
    record = load_run(run_dir)
    assert record.manifest["stop_reason"] == "interrupted"
    last = record.steps[-1]
    checkpoint = json.loads((run_dir / "checkpoints" / f"{last['step']:06d}.json").read_text())
    assert checkpoint["reason"] == "interrupted"
    # The interrupted step ran to completion: its recorded hash is the checkpointed state.
    import hashlib

    state = (run_dir / "checkpoints" / f"{last['step']:06d}.state").read_bytes()
    assert hashlib.sha256(state).hexdigest() == last["state_hash"]


def test_random_agent_resumes_its_sequence(workdir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    args = ["experiments/fake_random.toml", "--set", "limits.steps=12"]
    whole = new_run(workdir, *args)
    interrupt_on_call(6, monkeypatch, RandomAgent)
    broken = new_run(workdir, *args)
    monkeypatch.undo()
    monkeypatch.chdir(workdir)
    assert main(["resume", str(broken)]) == 0
    assert [e["action"] for e in load_run(broken).steps] == [
        e["action"] for e in load_run(whole).steps
    ]


def test_agent_without_state_is_recorded(
    workdir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(ScriptedAgent, "save", lambda self: None)
    run_dir = new_run(workdir, "experiments/long_scripted.toml", "--set", "limits.steps=5")
    capsys.readouterr()
    assert main(["resume", str(run_dir), "--set", "limits.steps=8"]) == 0
    assert "no longer comparable" in capsys.readouterr().err
    assert load_run(run_dir).manifest["interventions"][0]["agent_state"] is False


def test_resume_refusals(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    done = new_run(workdir, "experiments/fake_random.toml")  # ends with success
    assert main(["resume", str(done)]) == 2
    assert "already ended with success" in capsys.readouterr().err

    crashed = new_run(workdir, "experiments/long_scripted.toml", "--set", "limits.steps=10")
    (crashed / "checkpoints" / "000010.json").unlink()  # as if it stopped after step 7's
    assert main(["resume", str(crashed)]) == 2
    assert "latest checkpoint" in capsys.readouterr().err

    assert main(["resume", str(workdir)]) == 2
    assert "not a run directory" in capsys.readouterr().err


def test_view_marks_the_resume(workdir: Path) -> None:
    run_dir = new_run(workdir, "experiments/long_scripted.toml", "--set", "limits.steps=5")
    assert main(["resume", str(run_dir), "--set", "limits.steps=8"]) == 0
    assert main(["view", str(run_dir), "--no-open"]) == 0
    html = (run_dir / "view.html").read_text()
    data = json.loads(
        html[html.index('type="application/json">') + 24 : html.index("</script>")].replace(
            "<\\/", "</"
        )
    )
    assert data["steps"][5]["resumed"] == ["resumed"]
    assert len(data["steps"]) == 9
