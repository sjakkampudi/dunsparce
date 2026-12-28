from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from dunsparce.cli import main

ROOT = Path(__file__).resolve().parents[1]
FAKE = ROOT / "experiments" / "fake_random.toml"


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run_dirs(root: Path) -> list[Path]:
    return sorted((root / "runs").iterdir()) if (root / "runs").exists() else []


def test_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "usage: dunsparce" in capsys.readouterr().out


def test_no_command_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "usage: dunsparce" in capsys.readouterr().out


def test_run_fake_experiment(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "experiments/fake_random.toml"]) == 0
    out = capsys.readouterr().out
    assert "step    1 " in out
    assert "stopped: success" in out
    (run,) = run_dirs(workdir)
    assert f"run directory: runs/{run.name}" in out
    manifest = json.loads((run / "run.json").read_text())
    assert manifest["stop_reason"] == "success"
    assert manifest["seed"] == 0
    assert manifest["config"]["agent"]["type"] == "random"
    assert len(list((run / "frames").glob("*.png"))) == manifest["totals"]["steps"] + 1


def test_set_step_limit(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "experiments/fake_random.toml", "--set", "limits.steps=3"]) == 0
    assert "stopped: step_limit after 3 steps" in capsys.readouterr().out


def test_check(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "experiments/fake_random.toml"]) == 0
    assert capsys.readouterr().out.startswith("ok: counter/press_a")
    assert run_dirs(workdir) == []


def test_broken_config_exits_2_listing_every_problem(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        [
            "run",
            "experiments/fake_random.toml",
            "--set",
            "agent.type=nope",
            "--set",
            "limits.steps=0",
        ]
    )
    assert code == 2
    err = capsys.readouterr().err
    assert "unknown agent type 'nope'" in err
    assert "limits.steps" in err
    assert run_dirs(workdir) == []


def test_missing_experiment_file(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "experiments/nope.toml"]) == 2
    assert "experiment file not found" in capsys.readouterr().err


def test_same_seed_same_trace(workdir: Path) -> None:
    for _ in range(2):
        assert main(["run", "experiments/fake_random.toml"]) == 0
    traces = []
    for run in run_dirs(workdir):
        lines = (run / "events.jsonl").read_text().splitlines()
        steps = [json.loads(x) for x in lines if '"type": "step"' in x]
        traces.append([(e["action"], e["state_hash"]) for e in steps])
    assert len(traces) == 2 and traces[0] == traces[1]


def test_different_seed_different_actions(workdir: Path) -> None:
    main(["run", "experiments/fake_random.toml", "--set", "limits.steps=5"])
    main(["run", "experiments/fake_random.toml", "--set", "limits.steps=5", "--set", "seed=1"])
    a, b = run_dirs(workdir)
    assert (a / "events.jsonl").read_text() != (b / "events.jsonl").read_text()
