"""Plays a fixed list of actions from the experiment file, each with its own thought."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from dunsparce.core.types import (
    Action,
    AgentContext,
    AgentError,
    Decision,
    Observation,
    Usage,
)


class ScriptedAgent:
    """`script` is a list of tables: `action` (name), `args` (table), optional `thought`.
    When the script runs out the agent raises `AgentError`, ending the run."""

    accepts = frozenset({"image", "text", "json", "array"})  # it ignores them all
    reports_cost = True  # no model calls: cost is known to be zero

    def __init__(self, script: Sequence[Mapping[str, Any]]) -> None:
        if not script:
            raise ValueError("script must list at least one action")
        self.script: list[tuple[Action, str | None]] = []
        for i, entry in enumerate(script):
            if not isinstance(entry, Mapping) or not isinstance(entry.get("action"), str):
                raise TypeError(f"script[{i}] needs an 'action' name")
            unknown = set(entry) - {"action", "args", "thought"}
            if unknown:
                raise ValueError(f"script[{i}] has unknown keys {sorted(unknown)}")
            self.script.append(
                (Action(entry["action"], dict(entry.get("args", {}))), entry.get("thought"))
            )
        self.identity: Mapping[str, str] = {"type": "scripted"}
        self.position = 0

    def setup(self, ctx: AgentContext) -> None:
        self.position = 0

    def act(self, obs: Observation) -> Decision:
        if self.position >= len(self.script):
            raise AgentError(f"script finished after {len(self.script)} actions")
        action, thought = self.script[self.position]
        self.position += 1
        return Decision(action=action, thought=thought, usage=Usage(cost_usd=Decimal(0)))

    def save(self) -> bytes | None:
        return str(self.position).encode()

    def load(self, state: bytes) -> None:
        self.position = int(state.decode())

    def close(self) -> None:
        pass
