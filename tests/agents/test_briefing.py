"""The start briefing: what a player knows at the start that the screen does not show."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from dunsparce.cli import main
from dunsparce.core.config import ConfigError, assemble, load_toml
from dunsparce.games.pokemon_red.game import PokemonRed

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run(workdir: Path, *sets: str) -> Path:
    args = ["run", "experiments/gridworld_llm_stub.toml"]
    for item in sets:
        args += ["--set", item]
    assert main(args) == 0
    return max((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)


def first_system_prompt(run_dir: Path) -> str:
    line = (run_dir / "agent" / "exchanges.jsonl").read_text().splitlines()[0]
    for message in json.loads(line)["request"]:
        for part in message.get("parts", []):
            if part.get("part_kind") == "system-prompt":
                return part["content"]
    raise AssertionError("no system prompt")


def test_the_briefing_is_shown_and_recorded_only_when_on(workdir: Path) -> None:
    off = run(workdir, "limits.steps=1")
    on = run(workdir, "limits.steps=1", "agent.briefing=true")
    assert "Where you start" not in first_system_prompt(off)
    prompt = first_system_prompt(on)
    assert "Where you start: You start in the larger of two rooms." in prompt
    assert prompt.index("Your goal:") < prompt.index("Where you start:")
    assistance = {
        name: json.loads((d / "run.json").read_text())["assistance"]
        for name, d in (("off", off), ("on", on))
    }
    assert "briefing" not in assistance["off"]
    assert assistance["on"]["briefing"] == "You start in the larger of two rooms."


def test_a_scenario_without_a_briefing_refuses_it() -> None:
    raw = load_toml(ROOT / "experiments" / "fake_llm_stub.toml")
    raw["agent"]["briefing"] = True
    with pytest.raises(ConfigError) as err:
        assemble(raw, base_dir=ROOT)
    assert any("has no briefing" in p for p in err.value.problems)


def test_red_scenarios_say_where_the_player_starts() -> None:
    scenarios = PokemonRed().scenarios()
    for name in ("pokemon_red/exit_house", "pokemon_red/brock"):
        assert "bedroom" in scenarios[name].briefing
        assert "Pallet Town" in scenarios[name].briefing
    assert "Pallet Town" in scenarios["pokemon_red/viridian"].briefing
