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


def test_state_build_errors(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["state", "build", "counter/nope"]) == 2
    assert "unknown state 'counter/nope' (known: counter/three_a)" in capsys.readouterr().err
    assert main(["state", "build", "zelda/x"]) == 2
    assert "unknown game type 'zelda'" in capsys.readouterr().err


def test_state_build_requires_the_rom_of_rom_games(
    workdir: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from dunsparce.core import registry

    monkeypatch.setitem(registry.REGISTRY["game"], "romgame", "tests_cli_support:RomGame")
    (workdir / "tests_cli_support.py").write_text(
        "from dunsparce.testing.fake import CounterGame\n"
        "class RomGame(CounterGame):\n"
        "    id = 'romgame'\n"
        "    rom_required = True\n"
    )
    monkeypatch.syspath_prepend(str(workdir))
    monkeypatch.delenv("DUNSPARCE_ROM", raising=False)
    assert main(["state", "build", "romgame/three_a"]) == 2
    assert "ROM not found: roms/romgame.gb" in capsys.readouterr().err


def from_state(*extra: str) -> list[str]:
    return ["experiments/fake_random.toml", "--set", 'scenario="counter/from_state"', *extra]


def test_state_start_end_to_end(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Before the state exists, assembly says how to build it.
    assert main(["check", *from_state()]) == 2
    assert "dunsparce state build counter/three_a" in capsys.readouterr().err

    assert main(["state", "build", "counter/three_a"]) == 0
    first = capsys.readouterr().out
    assert main(["state", "build", "counter/three_a"]) == 0
    assert capsys.readouterr().out == first  # same bytes, same hash
    state = workdir / "states" / "counter" / "three_a.state"
    assert state.exists() and state.with_suffix(".json").exists()

    assert main(["run", *from_state("--set", "limits.steps=2")]) == 0
    (run,) = run_dirs(workdir)
    manifest = json.loads((run / "run.json").read_text())
    assert manifest["start"]["type"] == "state_file"
    assert manifest["start"]["sha256"] == manifest["start_state_sha256"]
    assert (run / "start.state").read_bytes() == state.read_bytes()
    # The run begins where the state left off: A already pressed three times.
    events = [json.loads(x) for x in (run / "events.jsonl").read_text().splitlines()]
    assert events[1] == {**events[1], "type": "milestone", "name": "first_a", "step": 0}
    first_step = next(e for e in events if e["type"] == "step")
    assert first_step["game_state"]["a_presses"] >= 3


def test_state_sidecar_mismatch_is_refused(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["state", "build", "counter/three_a"]) == 0
    sidecar = workdir / "states" / "counter" / "three_a.json"
    data = json.loads(sidecar.read_text())
    data["emulator"]["version"] = "0"
    sidecar.write_text(json.dumps(data))
    capsys.readouterr()
    assert main(["run", *from_state()]) == 2
    assert "was made with fake 0, not fake 1" in capsys.readouterr().err
    assert run_dirs(workdir) == []


def test_window_flag_is_an_emulator_option(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The fake emulator has no window, so --window is a configuration error for it.
    assert main(["run", "experiments/fake_random.toml", "--window"]) == 2
    assert "emulator: unknown option 'window'" in capsys.readouterr().err


def test_trials_share_a_group_with_consecutive_seeds(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["run", "experiments/fake_random.toml", "--trials", "3", "--set", "limits.steps=4"]
    assert main(args) == 0
    manifests = [json.loads((r / "run.json").read_text()) for r in run_dirs(workdir)]
    manifests.sort(key=lambda m: m["trial"])
    assert [m["seed"] for m in manifests] == [0, 1, 2]
    assert [m["trial"] for m in manifests] == [0, 1, 2]
    assert len({m["group"] for m in manifests}) == 1 and manifests[0]["group"].startswith("group-")
    assert len({m["run_id"] for m in manifests}) == 3


def test_trials_start_from_the_configured_seed(workdir: Path) -> None:
    args = ["run", "experiments/fake_random.toml", "--trials", "2", "--set", "seed=5"]
    assert main([*args, "--set", "limits.steps=2"]) == 0
    seeds = sorted(json.loads((r / "run.json").read_text())["seed"] for r in run_dirs(workdir))
    assert seeds == [5, 6]


def test_single_run_has_no_group(workdir: Path) -> None:
    assert main(["run", "experiments/fake_random.toml", "--set", "limits.steps=1"]) == 0
    (run,) = run_dirs(workdir)
    data = json.loads((run / "run.json").read_text())
    assert data["group"] is None and data["trial"] is None


def test_trials_must_be_positive(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "experiments/fake_random.toml", "--trials", "0"]) == 2
    assert "--trials must be at least 1" in capsys.readouterr().err
