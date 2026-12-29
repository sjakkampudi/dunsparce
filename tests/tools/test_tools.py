"""replay, view and runs, on fake runs."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from dunsparce.agents.random import RandomAgent
from dunsparce.cli import main
from dunsparce.tools.runs import load_run

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def new_run(workdir: Path, *args: str) -> Path:
    before = set((workdir / "runs").iterdir()) if (workdir / "runs").exists() else set()
    assert main(["run", "experiments/fake_random.toml", *args]) == 0
    (run,) = set((workdir / "runs").iterdir()) - before
    return run


def steps_of(run: Path) -> list[dict]:
    return load_run(run).steps


# -- replay ----------------------------------------------------------------------------------


def test_replay_verifies(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = new_run(workdir)
    n = len(steps_of(run))
    capsys.readouterr()
    assert main(["replay", str(run)]) == 0
    assert capsys.readouterr().out.strip() == f"verified {n} steps"


def test_replay_catches_a_tampered_action_at_its_step(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(workdir)
    copy = workdir / "tampered"
    shutil.copytree(run, copy)
    lines = (copy / "events.jsonl").read_text().splitlines()
    for i, line in enumerate(lines):
        event = json.loads(line)
        if event["type"] == "step" and event["step"] == 7:
            event["action"] = {"name": "wait", "args": {"frames": 1}}
            lines[i] = json.dumps(event)
    (copy / "events.jsonl").write_text("\n".join(lines) + "\n")
    capsys.readouterr()
    assert main(["replay", str(copy)]) == 3
    assert "MISMATCH at step 7" in capsys.readouterr().err


def test_replay_refuses_a_changed_start_state(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(workdir)
    (run / "start.state").write_bytes(b"other")
    assert main(["replay", str(run)]) == 2
    assert "does not match the hash recorded" in capsys.readouterr().err


def test_replay_to_step_saves_a_usable_state(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(workdir)
    out = workdir / "states" / "counter" / "step5.state"
    assert main(["replay", str(run), "--to-step", "5", "--save-state", str(out)]) == 0
    assert "verified 5 steps" in capsys.readouterr().out
    sidecar = json.loads(out.with_suffix(".json").read_text())
    assert sidecar["made_by"].endswith("--to-step 5")
    assert sidecar["emulator"] == {"name": "fake", "version": "1"}
    # The saved state is the state recorded after step 5.
    import hashlib

    recorded = steps_of(run)[4]["state_hash"]
    assert hashlib.sha256(out.read_bytes()).hexdigest() == recorded


def test_replay_save_state_needs_to_step(workdir: Path) -> None:
    run = new_run(workdir)
    assert main(["replay", str(run), "--save-state", "x.state"]) == 2
    assert main(["replay", str(run), "--to-step", "999"]) == 2


def test_replay_video(workdir: Path) -> None:
    from PIL import Image

    run = new_run(workdir, "--set", "limits.steps=12")
    out = workdir / "run.gif"
    assert main(["replay", str(run), "--video", str(out)]) == 0
    emulated_ms = load_run(run).manifest["totals"]["frames"] * 1000 / 60
    with Image.open(out) as gif:
        assert gif.n_frames > 12  # motion within decisions, not one picture per step
        total = 0
        for i in range(gif.n_frames):
            gif.seek(i)
            total += gif.info["duration"]
    # The GIF plays in real time: its length matches the emulated time.
    assert abs(total - emulated_ms) / emulated_ms < 0.05


def test_replay_window_echoes_decisions(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # The fake emulator has no window option, so --window is refused for it: the window path
    # itself is covered by the PyBoy tests and the ROM tests.
    run = new_run(workdir, "--set", "limits.steps=2")
    assert main(["replay", str(run), "--window"]) == 2
    assert "unknown option 'window'" in capsys.readouterr().err


# -- view --------------------------------------------------------------------------------------


def view_data(run: Path) -> dict:
    html = (run / "view.html").read_text()
    start = html.index('<script id="data" type="application/json">') + len(
        '<script id="data" type="application/json">'
    )
    return json.loads(html[start : html.index("</script>", start)].replace("<\\/", "</"))


def test_view_contains_every_thought_and_action(workdir: Path) -> None:
    run = new_run(workdir)
    assert main(["view", str(run), "--no-open"]) == 0
    data = view_data(run)
    recorded = steps_of(run)
    assert len(data["steps"]) == len(recorded) + 1  # plus the start frame
    for shown, event in zip(data["steps"][1:], recorded, strict=True):
        assert shown["thought"] == event["thought"]
        assert shown["action"] == event["action"]
        assert shown["frame"] in data["images"]
    assert data["steps"][-1]["milestones"] == ["ten_a"]
    assert data["run"]["stop_reason"] == "success"
    # Self-contained: frames are embedded, nothing is referenced from disk.
    assert 'src="frames/' not in (run / "view.html").read_text()


def test_view_shows_rejected_actions(workdir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from dunsparce.core.types import Action, Decision

    monkeypatch.setattr(
        RandomAgent,
        "act",
        lambda self, obs: Decision(Action("press_buttons", {"buttons": ["Z"]}), thought="oops"),
    )
    run = new_run(workdir, "--set", "limits.steps=2")
    assert main(["view", str(run), "--no-open"]) == 0
    step = view_data(run)["steps"][1]
    assert "unknown buttons" in step["action_error"]


def interrupt_after(n: int, monkeypatch: pytest.MonkeyPatch) -> None:
    original = RandomAgent.act
    calls = {"n": 0}

    def act(self, obs):
        calls["n"] += 1
        if calls["n"] > n:
            raise KeyboardInterrupt
        return original(self, obs)

    monkeypatch.setattr(RandomAgent, "act", act)


@pytest.mark.parametrize("steps", [3, 0])
def test_view_interrupted_and_empty_runs(
    workdir: Path, monkeypatch: pytest.MonkeyPatch, steps: int
) -> None:
    interrupt_after(steps, monkeypatch)
    run = new_run(workdir)
    assert load_run(run).manifest["stop_reason"] == "interrupted"
    assert main(["view", str(run), "--no-open"]) == 0
    data = view_data(run)
    assert len(data["steps"]) == steps + 1
    assert data["run"]["stop_reason"] == "interrupted"


def test_view_still_running_run_with_partial_line(workdir: Path) -> None:
    run = new_run(workdir, "--set", "limits.steps=3")
    manifest = json.loads((run / "run.json").read_text())
    for key in ("ended_at", "stop_reason", "totals"):
        manifest.pop(key)
    (run / "run.json").write_text(json.dumps(manifest))
    with (run / "events.jsonl").open("a") as f:
        f.write('{"type": "step", "step": 4, "acti')  # being written
    assert main(["view", str(run), "--no-open"]) == 0
    assert view_data(run)["run"]["stop_reason"] == "still running"


def test_view_rejects_a_non_run(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["view", str(workdir), "--no-open"]) == 2
    assert "not a run directory" in capsys.readouterr().err


# -- runs, labels and re-runs ------------------------------------------------------------------


def test_runs_lists_each_run(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a = new_run(workdir, "--label", "first", "--set", "limits.steps=3")
    b = new_run(workdir, "--set", "limits.steps=2")
    capsys.readouterr()
    assert main(["runs"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 2
    assert (
        lines[0].startswith(a.name) and "  first  counter/press_a  random  step_limit" in lines[0]
    )
    assert lines[1].startswith(b.name) and "  2 steps  $0" in lines[1]


def test_runs_diff_names_exactly_the_changed_keys(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a = new_run(workdir, "--label", "a", "--set", "limits.steps=3")
    b = new_run(
        workdir, "--label", "b", "--set", "limits.steps=3", "--set", "actions.max_sequence=5"
    )
    capsys.readouterr()
    assert main(["runs", "--diff", str(a), str(b)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "config.actions.max_sequence: 10 -> 5",
        'label: "a" -> "b"',
    ]


def test_run_from_repeats_the_configuration(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    a = new_run(workdir, "--label", "orig", "--set", "limits.steps=4", "--set", "seed=3")
    before = set((workdir / "runs").iterdir())
    assert main(["run", "--from", str(a)]) == 0
    (b,) = set((workdir / "runs").iterdir()) - before
    assert [e["action"] for e in steps_of(a)] == [e["action"] for e in steps_of(b)]
    assert load_run(b).manifest["label"] == "orig"
    capsys.readouterr()
    assert main(["runs", "--diff", str(a), str(b)]) == 0
    assert "no differences" in capsys.readouterr().out


def test_run_from_refuses_a_changed_start_state(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["state", "build", "counter/three_a"]) == 0
    a = new_run(workdir, "--set", 'scenario="counter/from_state"', "--set", "limits.steps=2")
    state = workdir / "states" / "counter" / "three_a.state"
    from dunsparce.testing.fake import FakeEmulator

    emu = FakeEmulator()
    emu.load(b"")
    emu.run(8, ("B",))
    emu.run(16)
    from dunsparce.core.states import write_state

    write_state(
        state,
        emu,
        rom_sha1=load_run(a).manifest["rom"]["sha1"],
        game_id="counter",
        made_by="test",
        description="a different state",
    )
    capsys.readouterr()
    assert main(["run", "--from", str(a)]) == 2
    assert "start state changed" in capsys.readouterr().err


def test_run_needs_an_experiment_or_from(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run"]) == 2
    assert "give an experiment file, or --from" in capsys.readouterr().err


def test_view_carries_notes_forward(workdir: Path) -> None:
    assert main(["run", "experiments/fake_llm_stub.toml"]) == 0
    (run,) = (workdir / "runs").iterdir()
    assert main(["view", str(run), "--no-open"]) == 0
    steps = view_data(run)["steps"]
    assert steps[1]["notes"] is None  # before the first update
    assert steps[2]["notes"]["goal"] == "Press A ten times."


def test_view_script_is_valid_javascript(workdir: Path, tmp_path: Path) -> None:
    import shutil as sh
    import subprocess

    node = sh.which("node")
    if node is None:
        pytest.skip("node is not installed")
    assert main(["run", "experiments/fake_llm_stub.toml"]) == 0
    (run,) = (workdir / "runs").iterdir()
    assert main(["view", str(run), "--no-open"]) == 0
    html = (run / "view.html").read_text()
    script = html[html.rindex("<script>") + len("<script>") : html.rindex("</script>")]
    path = tmp_path / "view.js"
    path.write_text(script)
    result = subprocess.run(
        [node, "--check", str(path)], check=False, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr


def test_runs_diff_names_a_changed_notes_section(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    stub = workdir / "experiments" / "fake_llm_stub.toml"
    section = '[agent.notes_sections.route]\nheading = "Route"\nguidance = "where you go."\n\n'
    (workdir / "experiments" / "route.toml").write_text(
        stub.read_text().replace("[agent.stub]", section + "[agent.stub]")
    )
    runs = []
    for experiment in ("fake_llm_stub.toml", "route.toml"):
        before = set((workdir / "runs").iterdir()) if (workdir / "runs").exists() else set()
        assert main(["run", f"experiments/{experiment}", "--set", "limits.steps=1"]) == 0
        (run,) = set((workdir / "runs").iterdir()) - before
        runs.append(run)
    capsys.readouterr()
    assert main(["runs", "--diff", str(runs[0]), str(runs[1])]) == 0
    out = capsys.readouterr().out
    assert "config.agent.notes_sections.route.guidance" in out
    assert "assistance.memory.sections.route.heading" in out
