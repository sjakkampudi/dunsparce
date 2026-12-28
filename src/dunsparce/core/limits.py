"""Budget accounting and stop reasons."""

from __future__ import annotations

import time
from collections.abc import Callable
from decimal import Decimal

from dunsparce.core.types import Limits, StopReason, Usage


class LimitTracker:
    def __init__(self, limits: Limits, clock: Callable[[], float] = time.monotonic) -> None:
        self.limits = limits
        self.clock = clock
        self.started = clock()
        self.steps = 0
        self.frames = 0
        self.invalid_actions = 0
        self.consecutive_invalid = 0
        self.requests = 0
        self.input_tokens: int | None = 0
        self.output_tokens: int | None = 0
        self.cost_usd: Decimal | None = Decimal(0)  # None once any cost was unknown
        self.cost_unknown_seen = False

    def restore(self, saved: dict) -> None:
        """Continue counting from a checkpoint's `counters` (see `counters()`)."""
        self.steps = saved["steps"]
        self.frames = saved["frames"]
        self.invalid_actions = saved["invalid_actions"]
        self.consecutive_invalid = saved["consecutive_invalid"]
        self.requests = saved["requests"]
        self.input_tokens = saved["input_tokens"]
        self.output_tokens = saved["output_tokens"]
        cost = saved["cost_usd"]
        self.cost_usd = None if cost is None else Decimal(cost)
        self.cost_unknown_seen = saved["cost_unknown_seen"]
        self.started = self.clock() - saved["wall_seconds"]  # time already used still counts

    def counters(self) -> dict:
        """Everything needed to continue counting exactly, for checkpoints."""
        return {
            "steps": self.steps,
            "frames": self.frames,
            "invalid_actions": self.invalid_actions,
            "consecutive_invalid": self.consecutive_invalid,
            "requests": self.requests,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": None if self.cost_usd is None else str(self.cost_usd),
            "cost_unknown_seen": self.cost_unknown_seen,
            "wall_seconds": self.elapsed,
        }

    @property
    def elapsed(self) -> float:
        return self.clock() - self.started

    def add_usage(self, usage: Usage | None) -> None:
        if usage is None:
            usage = Usage()
            unknown_cost = True
        else:
            unknown_cost = usage.cost_usd is None
        self.requests += usage.requests
        self.input_tokens = _add(self.input_tokens, usage.input_tokens, usage.requests)
        self.output_tokens = _add(self.output_tokens, usage.output_tokens, usage.requests)
        if unknown_cost:
            self.cost_unknown_seen = True
            self.cost_usd = None
        elif self.cost_usd is not None:
            self.cost_usd += usage.cost_usd

    def add_step(self, frames: int, invalid: bool) -> None:
        self.steps += 1
        self.frames += frames
        if invalid:
            self.invalid_actions += 1
            self.consecutive_invalid += 1
        else:
            self.consecutive_invalid = 0

    def exceeded(self) -> StopReason | None:
        lim = self.limits
        if lim.spend_usd is not None:
            if self.cost_unknown_seen and not lim.allow_unknown_cost:
                return StopReason.COST_UNKNOWN
            if self.cost_usd is not None and self.cost_usd >= lim.spend_usd:
                return StopReason.SPEND_LIMIT
        if self.consecutive_invalid >= lim.consecutive_invalid:
            return StopReason.INVALID_ACTIONS
        if self.steps >= lim.steps:
            return StopReason.STEP_LIMIT
        if lim.frames is not None and self.frames >= lim.frames:
            return StopReason.FRAME_LIMIT
        if lim.wall_seconds is not None and self.elapsed >= lim.wall_seconds:
            return StopReason.TIME_LIMIT
        return None

    def totals(self) -> dict:
        return {
            "steps": self.steps,
            "frames": self.frames,
            "wall_seconds": round(self.elapsed, 3),
            "requests": self.requests,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": "unknown" if self.cost_usd is None else str(self.cost_usd),
            "invalid_actions": self.invalid_actions,
        }


def _add(total: int | None, value: int | None, requests: int) -> int | None:
    """Token totals become unknown once a request reported no count."""
    if total is None:
        return None
    if value is None:
        return total if requests == 0 else None
    return total + value
