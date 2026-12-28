from __future__ import annotations

from pathlib import Path

import pytest

from dunsparce.agents.scripted import ScriptedAgent
from dunsparce.core.types import AgentContext, AgentError, Observation

OBS = Observation(step=0, frame=0, parts={})
CTX = AgentContext(goal="", actions=(), observation_parts={}, seed=0, workdir=Path("."))


def test_plays_script_with_thoughts_then_stops() -> None:
    agent = ScriptedAgent(
        [
            {"action": "press_buttons", "args": {"buttons": ["A"]}, "thought": "press A"},
            {"action": "wait", "args": {"frames": 5}},
        ]
    )
    agent.setup(CTX)
    first = agent.act(OBS)
    assert first.action.name == "press_buttons" and first.thought == "press A"
    assert first.usage is not None and first.usage.cost_usd == 0
    assert agent.act(OBS).thought is None
    with pytest.raises(AgentError, match="script finished"):
        agent.act(OBS)


def test_save_and_load_position() -> None:
    agent = ScriptedAgent([{"action": "wait", "args": {"frames": 1}}] * 3)
    agent.setup(CTX)
    agent.act(OBS)
    other = ScriptedAgent([{"action": "wait", "args": {"frames": 1}}] * 3)
    other.load(agent.save())
    assert other.position == 1


@pytest.mark.parametrize(
    "script, message",
    [
        ([], "at least one"),
        ([{"args": {}}], "needs an 'action'"),
        ([{"action": "wait", "argz": {}}], "unknown keys"),
    ],
)
def test_rejects_bad_scripts(script: list, message: str) -> None:
    with pytest.raises((TypeError, ValueError), match=message):
        ScriptedAgent(script)
