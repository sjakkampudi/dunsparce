"""The LLM agent end to end through the CLI, on the fake game with the stub model."""

from __future__ import annotations

import json
import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from dunsparce.cli import main
from dunsparce.tools.runs import load_run

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def only_run(workdir: Path) -> Path:
    (run,) = (workdir / "runs").iterdir()
    return run


def test_stub_run_records_thoughts_resources_and_usage(workdir: Path) -> None:
    assert main(["run", "experiments/fake_llm_stub.toml"]) == 0
    record = load_run(only_run(workdir))
    m = record.manifest
    assert m["stop_reason"] == "success"
    assert m["agent"] == {"type": "llm", "model": "stub", "provider": "stub"}
    assert [r["id"] for r in m["resources"]] == ["counter/rules"]
    assert m["assistance"]["memory"]["type"] == "notes"
    assert list(m["assistance"]["memory"]["sections"]) == ["goal", "plan", "world"]
    assert m["assistance"]["resources"][0]["selection"] == "catalog"
    assert m["totals"]["requests"] == 4 and Decimal(m["totals"]["cost_usd"]) == Decimal("0.0008")
    first, second = record.steps
    assert first["thought"].startswith("Let me check how this game works")
    assert first["info"]["resources_read"] == ["counter/rules"]
    assert second["info"]["notes_updated"] is True
    assert first["usage"]["input_tokens"] > 0
    exchanges = (record.path / "agent" / "exchanges.jsonl").read_text().splitlines()
    assert len(exchanges) == 4


def test_thought_appears_in_view(workdir: Path) -> None:
    assert main(["run", "experiments/fake_llm_stub.toml"]) == 0
    run = only_run(workdir)
    assert main(["view", str(run), "--no-open"]) == 0
    html = (run / "view.html").read_text()
    assert "Let me check how this game works before pressing anything." in html


def test_spend_limit_stops_the_stub(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "experiments/fake_llm_stub.toml", "--set", "limits.spend_usd=0.0003"]) == 0
    assert load_run(only_run(workdir)).manifest["stop_reason"] == "spend_limit"


def test_unpriced_stub_with_a_spend_limit_is_refused(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["run", "experiments/fake_llm_stub.toml", "--set", "agent.stub.price=none"])
    assert code == 2
    assert "does not report cost" in capsys.readouterr().err
    assert not (workdir / "runs").exists()


def test_unpriced_stub_runs_with_the_opt_out(workdir: Path) -> None:
    args = ["--set", "agent.stub.price=none", "--set", "limits.allow_unknown_cost=true"]
    assert main(["run", "experiments/fake_llm_stub.toml", *args]) == 0
    m = load_run(only_run(workdir)).manifest
    assert m["totals"]["cost_usd"] == "unknown"
    assert m["limits"]["allow_unknown_cost"] is True


def test_missing_key_is_a_config_error_before_any_run_directory(
    workdir: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    text = (workdir / "experiments" / "fake_llm_stub.toml").read_text()
    text = text.replace('model = "stub"', 'model = "anthropic:claude-haiku-5-5"')
    text = text[: text.index("[agent.stub]")] + text[text.index("[resources]") :]
    (workdir / "experiments" / "fake_haiku.toml").write_text(text)
    assert main(["check", "experiments/fake_haiku.toml"]) == 0  # check needs no key
    capsys.readouterr()
    assert main(["run", "experiments/fake_haiku.toml"]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err
    assert not (workdir / "runs").exists()


def test_run_from_refuses_a_changed_resource(
    workdir: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["run", "experiments/fake_llm_stub.toml"]) == 0
    run = only_run(workdir)
    manifest = json.loads((run / "run.json").read_text())
    manifest["resources"][0]["sha256"] = "0" * 64  # as if the file had changed since
    (run / "run.json").write_text(json.dumps(manifest))
    capsys.readouterr()
    assert main(["run", "--from", str(run)]) == 2
    assert "resource 'counter/rules' changed" in capsys.readouterr().err


def test_replay_of_an_llm_run_needs_no_model(
    workdir: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["run", "experiments/fake_llm_stub.toml"]) == 0
    capsys.readouterr()
    assert main(["replay", str(only_run(workdir))]) == 0
    assert "verified 2 steps" in capsys.readouterr().out
