"""Plain data types shared by the core and every component.

The core never interprets game-specific content: observation parts, action arguments and
game state are opaque to it beyond the fields defined here.
"""

from __future__ import annotations

import enum
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from dunsparce.core.resources import ResourceCatalog

Visibility = Literal["human", "privileged"]
PartKind = Literal["image", "text", "json", "array"]
ActionLevel = Literal["raw", "sequence", "macro"]


@dataclass(frozen=True)
class Part:
    kind: PartKind
    data: Any  # PNG bytes, str, JSON-able dict, ndarray
    visibility: Visibility
    source: str  # adapter id, e.g. "screen"


@dataclass(frozen=True)
class PartSpec:
    kind: PartKind
    visibility: Visibility


@dataclass(frozen=True)
class Observation:
    step: int  # decisions taken so far
    frame: int  # emulated frames since scenario start
    parts: Mapping[str, Part]
    last_action_error: str | None = None
    # The last action's navigation.ActionReport, when the action adapter records one. Agents
    # tell the model only when its `show` is set (actions.report_presses).
    last_action_report: Any = None


@dataclass(frozen=True)
class ActionSpec:
    name: str
    description: str
    parameters: dict  # JSON Schema for the arguments object
    level: ActionLevel


@dataclass(frozen=True)
class Action:
    name: str
    args: Mapping[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict:
        return {"name": self.name, "args": dict(self.args)}


@dataclass(frozen=True)
class Usage:
    requests: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    cost_usd: Decimal | None = None  # None means unknown, never zero
    latency_s: float = 0.0

    def to_json(self) -> dict:
        return {
            "requests": self.requests,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "cost_usd": None if self.cost_usd is None else str(self.cost_usd),
            "latency_s": self.latency_s,
        }


@dataclass(frozen=True)
class Decision:
    action: Action
    thought: str | None = None
    usage: Usage | None = None
    info: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AgentContext:
    goal: str
    actions: Sequence[ActionSpec]
    observation_parts: Mapping[str, PartSpec]
    seed: int
    workdir: Path
    resources: ResourceCatalog = field(default_factory=ResourceCatalog)
    briefing: str = ""  # the scenario's; for agents that show it


@dataclass(frozen=True)
class StepResult:
    observation: Observation
    frames: int  # frames advanced by this step
    error: str | None  # why the action was rejected; None if it was executed
    # What the action's presses did (navigation.ActionReport), when the adapter records it.
    report: Any = None


class StopReason(enum.StrEnum):
    SUCCESS = "success"
    STEP_LIMIT = "step_limit"
    FRAME_LIMIT = "frame_limit"
    TIME_LIMIT = "time_limit"
    SPEND_LIMIT = "spend_limit"
    COST_UNKNOWN = "cost_unknown"
    INVALID_ACTIONS = "invalid_actions"
    AGENT_ERROR = "agent_error"
    EMULATOR_ERROR = "emulator_error"
    INTERRUPTED = "interrupted"


@dataclass(frozen=True)
class Limits:
    steps: int
    frames: int | None = None
    wall_seconds: float | None = None
    spend_usd: Decimal | None = None
    consecutive_invalid: int = 5
    allow_unknown_cost: bool = False


@dataclass(frozen=True)
class Milestone:
    name: str
    predicate: Callable[[Mapping[str, Any]], bool]  # over Game.state


@dataclass(frozen=True)
class PowerOn:
    pass


@dataclass(frozen=True)
class StateFile:
    path: Path  # relative paths are resolved against the working directory


@dataclass(frozen=True)
class Scenario:
    id: str  # "<game>/<name>"
    game: str
    start: PowerOn | StateFile
    goal: str  # agent-visible
    milestones: Sequence[Milestone]
    success: str  # name of the milestone that ends the run
    default_limits: Mapping[str, Any] = field(default_factory=dict)
    # What a human player knows at the start that the screen does not show: from the part of
    # the game the start state skipped, the box and the manual. Shown to an agent only when
    # it asks (the LLM agent's `briefing = true`), and then recorded in the assistance block.
    briefing: str = ""


@dataclass(frozen=True)
class MilestoneHit:
    name: str
    step: int
    frame: int


@dataclass(frozen=True)
class Progress:
    milestones: Sequence[MilestoneHit]  # all reached so far, in order reached
    new: Sequence[MilestoneHit]  # reached on this check
    state: Mapping[str, Any]  # evaluator-only game state; never shown to the agent
    success: bool


@dataclass(frozen=True)
class StateRecipe:
    """A scripted route from power-on to a start state, provided by a game."""

    name: str
    description: str
    build: Callable[[Any], None]  # takes a loaded Emulator at power-on


@dataclass(frozen=True)
class RomInfo:
    sha1: str
    title: str


class AgentError(Exception):
    """The agent could not produce an action. The run ends with `agent_error`."""


class EmulatorError(Exception):
    """The emulator failed while advancing. The run ends with `emulator_error`."""
