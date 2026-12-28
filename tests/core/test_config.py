from __future__ import annotations

import copy
from pathlib import Path

import pytest

from dunsparce.core import registry
from dunsparce.core.config import ConfigError, apply_overrides, assemble, load_toml, parse_value

ROOT = Path(__file__).resolve().parents[2]
BASE = load_toml(ROOT / "experiments" / "fake_random.toml")


def config(**changes: object) -> dict:
    raw = copy.deepcopy(BASE)
    apply_overrides(raw, [f"{k}={v}" for k, v in changes.items()])
    return raw


def problems(raw: dict) -> list[str]:
    with pytest.raises(ConfigError) as exc:
        assemble(raw)
    return exc.value.problems


def test_fake_experiment_assembles() -> None:
    a = assemble(config())
    assert a.scenario.id == "counter/press_a"
    assert a.limits.steps == 100 and a.limits.consecutive_invalid == 5
    assert a.resolved["limits"]["steps"] == 100
    a.close()


def test_scenario_default_limits_apply() -> None:
    raw = config()
    del raw["limits"]
    assert assemble(raw).limits.steps == 100  # CounterGame's scenario default


def test_parse_value() -> None:
    assert parse_value("3") == 3
    assert parse_value("true") is True
    assert parse_value("0.5") == 0.5
    assert parse_value("nope") == "nope"
    assert parse_value('"3"') == "3"
    assert parse_value("[1, 2]") == [1, 2]


def test_override_creates_nested_tables() -> None:
    raw: dict = {}
    assert apply_overrides(raw, ["agent.stub.price=0.01"]) == []
    assert raw == {"agent": {"stub": {"price": 0.01}}}
    assert apply_overrides(raw, ["nonsense"]) == ["--set 'nonsense': expected key=value"]


def test_missing_required_section() -> None:
    raw = config()
    del raw["agent"]
    assert "agent: required key is missing" in problems(raw)


def test_misspelt_key_gets_a_suggestion() -> None:
    raw = config()
    raw["limits"]["stpes"] = 3
    assert "limits.stpes: unknown key (did you mean 'steps'?)" in problems(raw)


def test_misspelt_component_option() -> None:
    raw = config(**{"actions.max_sequnce": 3})
    assert any(
        "actions: unknown option 'max_sequnce'" in p and "max_sequence" in p for p in problems(raw)
    )


def test_bad_option_value() -> None:
    assert any(
        "max_sequence must be at least 1" in p
        for p in problems(config(**{"actions.max_sequence": 0}))
    )


def test_all_problems_reported_together() -> None:
    found = problems(config(**{"agent.type": "nope", "limits.steps": 0}))
    assert any(p.startswith("agent.type: unknown agent type 'nope'") for p in found)
    assert any(p.startswith("limits.steps:") for p in found)


def test_unknown_scenario_and_game() -> None:
    assert any(
        "unknown scenario 'counter/nope'" in p for p in problems(config(scenario='"counter/nope"'))
    )
    assert any("unknown game type 'zelda'" in p for p in problems(config(scenario='"zelda/x"')))


def test_unknown_observation_part() -> None:
    raw = config()
    raw["observation"]["parts"] = ["screen", "ram_dump"]
    assert any("unknown observation type 'ram_dump'" in p for p in problems(raw))


def test_spend_limit_needs_cost_reporting_agent() -> None:
    raw = config(**{"agent.type": '"tests_support:NoCostAgent"', "limits.spend_usd": 1})
    found = problems(raw)
    assert any("does not report cost" in p for p in found)
    raw["limits"]["allow_unknown_cost"] = True
    assemble(raw).close()


def test_dotted_path_components_and_compatibility_errors() -> None:
    raw = config(
        **{
            "emulator.type": '"tests_support:GbEmulator"',
            "agent.type": '"tests_support:TextOnlyAgent"',
        }
    )
    raw["observation"]["parts"] = ["screen", "tests_support:NeedsAudio"]
    found = problems(raw)
    assert any("platform mismatch" in p for p in found)
    assert any("needs ['audio']" in p for p in found)
    assert any("does not accept 'image' parts" in p for p in found)


def test_rom_required_game(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setitem(registry.REGISTRY["game"], "romgame", "tests_support:RomGame")
    monkeypatch.delenv("DUNSPARCE_ROM", raising=False)
    raw = config(scenario='"romgame/press_a"')
    assert any("no ROM configured" in p for p in problems(raw))
    raw["rom"] = {"path": str(tmp_path / "missing.gb")}
    assert any("ROM not found" in p and "missing.gb" in p for p in problems(raw))
    bad = tmp_path / "bad.gb"
    bad.write_bytes(b"wrong")
    raw["rom"] = {"path": str(bad)}
    assert any("unsupported ROM" in p for p in problems(raw))
    good = tmp_path / "good.gb"
    good.write_bytes(b"right")
    monkeypatch.setenv("DUNSPARCE_ROM", str(good))
    del raw["rom"]
    assert assemble(raw).rom == b"right"


# Components used above through dotted paths. They live in an importable module so that the
# registry can load them like any out-of-tree component.
SUPPORT = """
from dunsparce.testing.fake import CounterGame, FakeEmulator
from dunsparce.agents.random import RandomAgent
from dunsparce.core.types import PartSpec, RomInfo

class NoCostAgent(RandomAgent):
    reports_cost = False

class TextOnlyAgent(RandomAgent):
    accepts = frozenset({"text"})

class GbEmulator(FakeEmulator):
    platform = "gb"

class NeedsAudio:
    id = "audio"
    requires = frozenset({"audio"})
    parts = {"audio": PartSpec(kind="array", visibility="human")}
    def observe(self, emu, game):
        return {}

class RomGame(CounterGame):
    id = "romgame"
    rom_required = True
    def identify(self, rom):
        if rom != b"right":
            raise ValueError("unsupported ROM")
        return RomInfo(sha1="x", title="right")
    def scenarios(self):
        base = CounterGame().scenarios()["counter/press_a"]
        from dataclasses import replace
        return {"romgame/press_a": replace(base, id="romgame/press_a", game="romgame")}
"""


@pytest.fixture(autouse=True)
def support_module(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):
    path = tmp_path_factory.mktemp("support")
    (path / "tests_support.py").write_text(SUPPORT)
    monkeypatch.syspath_prepend(str(path))
    yield
