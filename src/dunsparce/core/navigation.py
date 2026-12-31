"""The navigation contract and press outcomes, for games played on a grid of positions.

A game may offer `nav(emu) -> NavState | None`. It reports where the player is in the
game's own grid coordinates and what is visible, as opaque keys: nothing here knows what an
area or a kind of cell means. Every piece of screen geometry comes from the game.

Press outcomes are measured by comparing the game's `NavState` before and after each press.
`NavStats` turns them into a run's summary counts. All of it is generic: the grid-world fake
in `dunsparce.testing.gridworld` exercises it without any real game.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from dunsparce.core.protocols import MemoryReader

Direction = tuple[int, int]  # (dx, dy); x grows to the right, y grows downward
Outcome = Literal["moved", "turned", "blocked"]


@dataclass(frozen=True)
class NavCell:
    x: int  # grid coordinates of the cell
    y: int
    kind: str  # opaque key: cells that look the same have the same kind
    rect: tuple[int, int, int, int]  # left, top, right, bottom on the screen, in pixels


@dataclass(frozen=True)
class NavState:
    area: Hashable  # opaque key for the current area
    x: int
    y: int
    facing: Direction
    free: bool  # a direction press now would be a walking move
    cells: Sequence[NavCell] = ()  # visible cells; empty when not free
    moves: Mapping[str, Direction] = field(default_factory=dict)  # button -> direction
    # Whether a direction press can turn the player on the spot while the way ahead is clear.
    # When False, as in games where a press always steps unless something is in the way, a
    # press that changes only the facing ran into something and is classified as blocked.
    turns_in_place: bool = True

    @property
    def position(self) -> tuple[Hashable, int, int]:
        return (self.area, self.x, self.y)

    def to_json(self) -> dict[str, Any]:
        """Compact: each cell is [x, y, kind, left, top, right, bottom]."""
        return {
            "area": self.area,
            "x": self.x,
            "y": self.y,
            "facing": list(self.facing),
            "free": self.free,
            "cells": [[c.x, c.y, c.kind, *c.rect] for c in self.cells],
            "moves": {button: list(d) for button, d in self.moves.items()},
            **({} if self.turns_in_place else {"turns_in_place": False}),
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> NavState:
        return cls(
            area=data["area"],
            x=data["x"],
            y=data["y"],
            facing=(data["facing"][0], data["facing"][1]),
            free=data["free"],
            cells=tuple(NavCell(c[0], c[1], c[2], (c[3], c[4], c[5], c[6])) for c in data["cells"]),
            moves={button: (d[0], d[1]) for button, d in data["moves"].items()},
            turns_in_place=data.get("turns_in_place", True),
        )


# The capability a game offering the contract provides, for observation adapters' `requires`.
CAPABILITY = "navigation"
FACING_WORDS = {(0, -1): "up", (0, 1): "down", (-1, 0): "left", (1, 0): "right"}


def position_line(state: NavState) -> str:
    facing = FACING_WORDS.get(tuple(state.facing))
    return f"Area {state.area}, x={state.x}, y={state.y}" + (
        f", facing {facing}." if facing else "."
    )


@runtime_checkable
class Navigable(Protocol):
    """The optional game capability. Games that do not offer it still run."""

    def nav(self, emu: MemoryReader) -> NavState | None: ...


NavReader = Callable[[MemoryReader], "NavState | None"]


def nav_reader(game: object) -> NavReader | None:
    """The game's `nav`, or None when the game does not offer the contract."""
    nav = getattr(game, "nav", None)
    return nav if callable(nav) else None


@dataclass(frozen=True)
class PressRecord:
    """One button press. `outcome` is set only for a move button pressed while free."""

    button: str
    outcome: Outcome | None
    before: tuple[Hashable, int, int] | None
    after: tuple[Hashable, int, int] | None

    def to_json(self) -> dict[str, Any]:
        return {
            "button": self.button,
            "outcome": self.outcome,
            "before": None if self.before is None else list(self.before),
            "after": None if self.after is None else list(self.after),
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> PressRecord:
        def pos(value: Any) -> tuple[Hashable, int, int] | None:
            return None if value is None else (value[0], value[1], value[2])

        return cls(data["button"], data["outcome"], pos(data["before"]), pos(data["after"]))


def classify(button: str, before: NavState | None, after: NavState | None) -> PressRecord:
    """What a press did: moved (position or area changed), turned (only the facing changed,
    in a game that turns in place) or blocked (neither, or only the facing in a game that does
    not). No outcome when the press was not a walking move."""
    if before is None or after is None or not before.free or button not in before.moves:
        return PressRecord(
            button,
            None,
            None if before is None else before.position,
            None if after is None else after.position,
        )
    if after.position != before.position:
        outcome: Outcome = "moved"
    elif after.facing != before.facing and before.turns_in_place:
        outcome = "turned"
    else:
        outcome = "blocked"
    return PressRecord(button, outcome, before.position, after.position)


StopReason = Literal["blocked", "area_changed", "not_free"]
STOP_TEXT = {
    "blocked": "a move was blocked",
    "area_changed": "you entered a different area",
    "not_free": "walking was interrupted (text, a menu, a battle or a scripted scene)",
}


@dataclass(frozen=True)
class ActionReport:
    """What one action's presses did, and why a closed-loop sequence stopped early.
    `show` says whether the agent is to be told (`actions.report_presses`)."""

    presses: tuple[PressRecord, ...]
    requested: int  # presses asked for
    stopped: StopReason | None = None  # set when presses were left unpressed
    show: bool = False

    def to_json(self) -> dict[str, Any]:
        return {
            "presses": [p.to_json() for p in self.presses],
            "requested": self.requested,
            "stopped": self.stopped,
            "show": self.show,
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> ActionReport:
        return cls(
            tuple(PressRecord.from_json(p) for p in data["presses"]),
            data["requested"],
            data["stopped"],
            data.get("show", False),
        )

    def describe(self) -> str:
        """Plain text for the agent."""
        words = []
        for press in self.presses:
            if press.outcome == "moved":
                words.append(f"{press.button} moved")
            elif press.outcome == "turned":
                words.append(f"{press.button} turned without moving")
            elif press.outcome == "blocked":
                words.append(f"{press.button} blocked (did not move)")
            else:
                words.append(f"{press.button} pressed")
        text = "What each press did: " + ", ".join(words) + "."
        if self.stopped is not None:
            text += (
                f" Stopped after {len(self.presses)} of {self.requested} presses: "
                f"{STOP_TEXT[self.stopped]}."
            )
        return text


class NavStats:
    """Run summary counts from press records.

    A blocked press repeats when the same position and button were blocked before: within
    the same action, or in an earlier decision. Tiles visited are the distinct positions
    before and after every press that had an outcome.
    """

    def __init__(self) -> None:
        self.direction_presses = 0
        self.moved = 0
        self.turned = 0
        self.blocked = 0
        self.repeats_within_action = 0
        self.repeats_across_decisions = 0
        self._blocked_before: set[tuple] = set()
        self._visited: set[tuple] = set()

    def add_action(self, presses: Sequence[PressRecord]) -> None:
        this_action: set[tuple] = set()
        for press in presses:
            if press.outcome is None:
                continue
            assert press.before is not None and press.after is not None
            self.direction_presses += 1
            self._visited.add(tuple(press.before))
            self._visited.add(tuple(press.after))
            if press.outcome == "moved":
                self.moved += 1
                continue
            if press.outcome == "turned":
                self.turned += 1
                continue
            self.blocked += 1
            key = (*press.before, press.button)
            if key in this_action:
                self.repeats_within_action += 1
            elif key in self._blocked_before:
                self.repeats_across_decisions += 1
            this_action.add(key)
        self._blocked_before |= this_action

    def totals(self) -> dict[str, int]:
        return {
            "direction_presses": self.direction_presses,
            "moved": self.moved,
            "turned": self.turned,
            "blocked": self.blocked,
            "repeats_within_action": self.repeats_within_action,
            "repeats_across_decisions": self.repeats_across_decisions,
            "tiles_visited": len(self._visited),
        }

    def to_json(self) -> dict[str, Any]:
        return {
            "counts": self.totals(),
            "blocked_before": sorted(list(k) for k in self._blocked_before),
            "visited": sorted(list(k) for k in self._visited),
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> NavStats:
        stats = cls()
        counts = data["counts"]
        for name in (
            "direction_presses",
            "moved",
            "turned",
            "blocked",
            "repeats_within_action",
            "repeats_across_decisions",
        ):
            setattr(stats, name, counts[name])
        stats._blocked_before = {tuple(k) for k in data["blocked_before"]}
        stats._visited = {tuple(k) for k in data["visited"]}
        return stats


def summary_text(counts: Mapping[str, int]) -> str:
    return (
        f"{counts['blocked']} blocked presses (repeats: {counts['repeats_within_action']} "
        f"within an action, {counts['repeats_across_decisions']} across decisions), "
        f"{counts['tiles_visited']} tiles visited"
    )
