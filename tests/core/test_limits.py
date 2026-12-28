from __future__ import annotations

from decimal import Decimal

from dunsparce.core.limits import LimitTracker
from dunsparce.core.types import Limits, StopReason, Usage


def tracker(**kw) -> LimitTracker:
    return LimitTracker(Limits(**{"steps": 10, **kw}), clock=lambda: 0.0)


def test_usage_sums_and_decimal_cost() -> None:
    t = tracker()
    t.add_usage(Usage(requests=2, input_tokens=100, output_tokens=5, cost_usd=Decimal("0.1")))
    t.add_usage(Usage(requests=1, input_tokens=50, output_tokens=5, cost_usd=Decimal("0.2")))
    assert (t.requests, t.input_tokens, t.output_tokens) == (3, 150, 10)
    assert t.cost_usd == Decimal("0.3")  # exact, not 0.30000000000000004


def test_missing_token_count_makes_total_unknown() -> None:
    t = tracker()
    t.add_usage(Usage(requests=1, input_tokens=None, output_tokens=3, cost_usd=Decimal(0)))
    assert t.input_tokens is None and t.output_tokens == 3
    t.add_usage(Usage(requests=1, input_tokens=5, output_tokens=3, cost_usd=Decimal(0)))
    assert t.input_tokens is None


def test_zero_request_decisions_keep_token_totals() -> None:
    t = tracker()
    t.add_usage(Usage(requests=0, cost_usd=Decimal(0)))
    assert t.input_tokens == 0


def test_missing_usage_is_unknown_cost() -> None:
    t = tracker()
    t.add_usage(None)
    assert t.cost_usd is None
    assert t.totals()["cost_usd"] == "unknown"


def test_spend_limit_is_reached_at_equality() -> None:
    t = tracker(spend_usd=Decimal("0.2"))
    t.add_usage(Usage(requests=1, cost_usd=Decimal("0.1")))
    assert t.exceeded() is None
    t.add_usage(Usage(requests=1, cost_usd=Decimal("0.1")))
    assert t.exceeded() is StopReason.SPEND_LIMIT


def test_step_and_invalid_counters() -> None:
    t = tracker(steps=3, consecutive_invalid=2)
    t.add_step(24, invalid=False)
    t.add_step(0, invalid=True)
    assert t.exceeded() is None
    t.add_step(0, invalid=True)
    assert t.exceeded() is StopReason.INVALID_ACTIONS
    assert (t.steps, t.frames, t.invalid_actions) == (3, 24, 2)


def test_time_limit_uses_clock() -> None:
    now = [0.0]
    t = LimitTracker(Limits(steps=10, wall_seconds=5), clock=lambda: now[0])
    assert t.exceeded() is None
    now[0] = 5.0
    assert t.exceeded() is StopReason.TIME_LIMIT
