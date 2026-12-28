"""Replays the actions recorded in a run's events.jsonl, with their recorded thoughts."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from typing import Any

from dunsparce.core.types import Action, AgentContext, AgentError, Decision, Observation, Usage


class ReplayAgent:
    accepts = frozenset({"image", "text", "json", "array"})
    reports_cost = True  # replaying makes no model calls

    def __init__(
        self,
        steps: Sequence[Mapping[str, Any]],
        run_id: str = "",
        on_act: Callable[[int, Mapping[str, Any]], None] | None = None,
    ) -> None:
        self.steps = list(steps)
        self.identity: Mapping[str, str] = {"type": "replay", "of": run_id}
        self.on_act = on_act
        self.position = 0

    def setup(self, ctx: AgentContext) -> None:
        self.position = 0

    def act(self, obs: Observation) -> Decision:
        if self.position >= len(self.steps):
            raise AgentError(f"the recorded run has only {len(self.steps)} steps")
        event = self.steps[self.position]
        self.position += 1
        if self.on_act is not None:
            self.on_act(self.position, event)
        action = event["action"]
        return Decision(
            action=Action(action["name"], dict(action.get("args", {}))),
            thought=event.get("thought"),
            usage=Usage(cost_usd=Decimal(0)),
            info={"replayed_step": event.get("step")},
        )

    def save(self) -> bytes | None:
        return str(self.position).encode()

    def load(self, state: bytes) -> None:
        self.position = int(state.decode())

    def close(self) -> None:
        pass
