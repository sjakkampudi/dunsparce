"""A seeded random agent that samples actions from their JSON Schemas."""

from __future__ import annotations

import json
import random
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from dunsparce.core.types import Action, ActionSpec, AgentContext, Decision, Observation, Usage


class RandomAgent:
    accepts = frozenset({"image", "text", "json", "array"})  # it ignores them all
    reports_cost = True  # it never calls a model, so its cost is known to be zero

    def __init__(self, max_wait_frames: int = 60) -> None:
        self.max_wait_frames = max_wait_frames
        self.identity: Mapping[str, str] = {"type": "random"}
        self.rng = random.Random(0)
        self.specs: list[ActionSpec] = []

    def setup(self, ctx: AgentContext) -> None:
        self.rng = random.Random(ctx.seed)
        self.specs = list(ctx.actions)

    def act(self, obs: Observation) -> Decision:
        spec = self.rng.choice(self.specs)
        args = sample(spec.parameters, self.rng, max_int=self.max_wait_frames)
        return Decision(
            action=Action(spec.name, args),
            thought="random choice",
            usage=Usage(requests=0, cost_usd=Decimal(0)),
        )

    def save(self) -> bytes | None:
        version, internal, gauss = self.rng.getstate()
        return json.dumps({"version": version, "internal": list(internal), "gauss": gauss}).encode()

    def load(self, state: bytes) -> None:
        data = json.loads(state)
        self.rng.setstate((data["version"], tuple(data["internal"]), data["gauss"]))

    def close(self) -> None:
        pass


def sample(schema: Mapping[str, Any], rng: random.Random, max_int: int | None = None) -> Any:
    """Sample a value from the small JSON Schema subset that action specs use."""
    if "enum" in schema:
        return rng.choice(list(schema["enum"]))
    kind = schema.get("type")
    if kind == "object":
        props = schema.get("properties", {})
        return {k: sample(v, rng, max_int) for k, v in props.items()}
    if kind == "array":
        low = schema.get("minItems", 0)
        high = schema.get("maxItems", low + 5)
        return [sample(schema["items"], rng, max_int) for _ in range(rng.randint(low, high))]
    if kind == "integer":
        low = schema.get("minimum", 0)
        high = schema.get("maximum", low + 100)
        if max_int is not None:
            high = max(low, min(high, max_int))
        return rng.randint(low, high)
    if kind == "boolean":
        return rng.random() < 0.5
    raise ValueError(f"cannot sample schema {schema!r}")
