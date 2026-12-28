"""Small helpers for core tests: a list-driven agent and a runner builder on fakes."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

from dunsparce.actions.controller import ControllerActions
from dunsparce.core.environment import Environment
from dunsparce.core.runner import Runner, RunResult
from dunsparce.core.trace import JsonlSink, RunDirectory
from dunsparce.core.types import (
    Action,
    AgentContext,
    AgentError,
    Decision,
    Limits,
    Observation,
    Usage,
)
from dunsparce.observations.screen import ScreenObservation
from dunsparce.testing.fake import CounterGame, FakeEmulator

PRESS_A = Action("press_buttons", {"buttons": ["A"]})
PRESS_B = Action("press_buttons", {"buttons": ["B"]})
INVALID = Action("press_buttons", {"buttons": ["Z"]})


class ListAgent:
    """Plays `actions` in order, then repeats the last one. Entries may be exceptions to raise."""

    accepts = frozenset({"image"})

    def __init__(
        self,
        actions: Sequence[Action | BaseException],
        cost: Decimal | None = Decimal(0),
        reports_cost: bool = True,
    ) -> None:
        self.actions = list(actions)
        self.cost = cost
        self.reports_cost = reports_cost
        self.identity = {"type": "list"}
        self.observations: list[Observation] = []
        self.ctx: AgentContext | None = None
        self.closed = False

    def setup(self, ctx: AgentContext) -> None:
        self.ctx = ctx

    def act(self, obs: Observation) -> Decision:
        self.observations.append(obs)
        i = min(len(self.observations) - 1, len(self.actions) - 1)
        item = self.actions[i]
        if isinstance(item, BaseException):
            raise item
        return Decision(
            action=item,
            thought=f"step {obs.step + 1}",
            usage=Usage(requests=1, input_tokens=10, output_tokens=2, cost_usd=self.cost),
        )

    def save(self) -> bytes | None:
        return json.dumps({"seen": len(self.observations)}).encode()

    def load(self, state: bytes) -> None:
        pass

    def close(self) -> None:
        self.closed = True


def make_runner(
    tmp_path: Path,
    agent: Any,
    *,
    steps: int = 50,
    emulator: FakeEmulator | None = None,
    clock: Callable[[], float] | None = None,
    checkpoint_every: int | None = None,
    **limits: Any,
) -> Runner:
    emulator = emulator or FakeEmulator()
    game = CounterGame()
    env = Environment(
        emulator, game, [ScreenObservation(scale=1)], ControllerActions(emulator.buttons)
    )
    run_dir = RunDirectory.create(tmp_path, "run")
    kwargs: dict[str, Any] = {}
    if clock is not None:
        kwargs["clock"] = clock
    return Runner(
        env,
        agent,
        game.scenarios()["counter/press_a"],
        Limits(steps=steps, **limits),
        rom=b"",
        start_state=None,
        seed=0,
        run_dir=run_dir,
        sinks=[JsonlSink(run_dir.path / "events.jsonl")],
        manifest={"run_id": "run"},
        checkpoint_every=checkpoint_every,
        **kwargs,
    )


def events(result: RunResult) -> list[dict]:
    assert result.run_dir is not None
    lines = (result.run_dir / "events.jsonl").read_text().splitlines()
    return [json.loads(line) for line in lines]


def manifest(result: RunResult) -> dict:
    assert result.run_dir is not None
    return json.loads((result.run_dir / "run.json").read_text())


__all__ = ["INVALID", "PRESS_A", "PRESS_B", "AgentError", "ListAgent", "events", "make_runner"]
