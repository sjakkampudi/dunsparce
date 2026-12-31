"""The LLM agent's navigation aids: options and prompt text. Generic: it reads only the
`nav` observation part (`dunsparce.core.navigation.NavState`) and press reports.

    [agent.navigation]
    position = true       # a line with the area, x, y and facing each turn (N3)
    map = true            # a map learned from play, in the newest turn (N5)
    min_evidence = 2      # tried cells of a kind before the map guesses about untried ones
    move_to = true        # a move_to(x, y) tool, routed on the learned map (N6)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from dunsparce.core.navigation import ActionReport, Direction, NavState

FEATURES = ("position", "map", "move_to")
# Route costs per cell: one already walked, or one only guessed walkable. Routes use no other.
DEFAULT_COSTS = {"stood": 1, "enterable": 2}
DEFAULT_MAP_SIZE = (21, 17)
DEFAULT_MIN_EVIDENCE = 2  # tried cells of a kind before the map guesses about untried ones


@dataclass(frozen=True)
class NavigationOptions:
    position: bool = False
    map: bool = False
    move_to: bool = False
    map_width: int = DEFAULT_MAP_SIZE[0]
    map_height: int = DEFAULT_MAP_SIZE[1]
    costs: Mapping[str, int] = field(default_factory=lambda: dict(DEFAULT_COSTS))
    min_evidence: int = DEFAULT_MIN_EVIDENCE

    @property
    def any(self) -> bool:
        return self.position or self.map or self.move_to

    def assistance(self) -> dict[str, Any]:
        out: dict[str, Any] = {name: getattr(self, name) for name in FEATURES}
        if self.map or self.move_to:
            out["map_window"] = [self.map_width, self.map_height]
        if self.move_to:
            out["costs"] = dict(self.costs)
        return out


def parse_options(value: Mapping[str, Any] | None) -> NavigationOptions:
    if value is None:
        return NavigationOptions()
    if not isinstance(value, Mapping):
        raise TypeError("agent.navigation must be a table")
    known = {*FEATURES, "map_width", "map_height", "costs", "min_evidence"}
    unknown = sorted(set(value) - known)
    if unknown:
        raise ValueError(f"agent.navigation: unknown keys {unknown}; known: {sorted(known)}")
    for name in FEATURES:
        if name in value and not isinstance(value[name], bool):
            raise ValueError(f"agent.navigation.{name} must be true or false")
    width = int(value.get("map_width", DEFAULT_MAP_SIZE[0]))
    height = int(value.get("map_height", DEFAULT_MAP_SIZE[1]))
    if width < 5 or height < 5 or width % 2 == 0 or height % 2 == 0:
        raise ValueError("agent.navigation map_width and map_height must be odd and at least 5")
    costs = dict(DEFAULT_COSTS)
    given = value.get("costs", {})
    if not isinstance(given, Mapping) or set(given) - set(DEFAULT_COSTS):
        raise ValueError(f"agent.navigation.costs: known keys are {sorted(DEFAULT_COSTS)}")
    for key, cost in given.items():
        if isinstance(cost, bool) or not isinstance(cost, int) or cost < 1:
            raise ValueError(f"agent.navigation.costs.{key} must be a positive integer")
        costs[key] = cost
    min_evidence = value.get("min_evidence", DEFAULT_MIN_EVIDENCE)
    if isinstance(min_evidence, bool) or not isinstance(min_evidence, int) or min_evidence < 1:
        raise ValueError("agent.navigation.min_evidence must be a positive integer")
    return NavigationOptions(
        min_evidence=min_evidence,
        position=bool(value.get("position", False)),
        map=bool(value.get("map", False)),
        move_to=bool(value.get("move_to", False)),
        map_width=width,
        map_height=height,
        costs=costs,
    )


POSITION_INSTRUCTIONS = (
    "Each turn you are told your position: the area you are in, your x and y coordinates "
    "in it, and the direction you face. x grows to the right and y grows downward. Area "
    "numbers are arbitrary labels: they say nothing about where areas lie relative to each "
    "other."
)


MAP_INSTRUCTIONS = (
    "Each turn you are also shown a map of the area around you, built only from your own "
    "moves in this game: where you have stood, which cells blocked you when you tried to "
    "enter them, and the exits you have used. Cells you have not tried are marked by how "
    "cells that look the same on screen behaved when you tried them; that is a guess, not a "
    "fact. Only the newest turn carries the map. Use it to avoid walls you have already hit "
    "and to find ways you have not tried."
)


MOVE_TO = "move_to"
MOVE_TO_INSTRUCTIONS = (
    "You can walk with move_to(x, y): it walks to that cell of the area you are in, along the "
    "shortest route on your map that uses only cells you have walked on or that look like "
    "cells you have walked on (marked . or +). Choose the destination yourself: an exit, a "
    "cell at the edge of where you have been, or a cell you can see on the screen. If no such "
    "route is known, move_to says so; walk into unknown ground with press_buttons. The walk "
    "stops early if something blocks it, the area changes, or walking is interrupted, and the "
    "map learns from it; call move_to again to try another way. Use press_buttons for "
    "everything that is not walking: talking, menus, text and battles."
)


def move_to_tool() -> dict[str, Any]:
    """Name, description and JSON Schema of the move_to tool."""
    return {
        "name": MOVE_TO,
        "description": (
            "Walk to the cell at x, y in the current area, along the best route known on "
            "your map. Takes one turn. Only while you are free to walk."
        ),
        "parameters_json_schema": {
            "type": "object",
            "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}},
            "required": ["x", "y"],
            "additionalProperties": False,
        },
    }


def buttons_for(path: Sequence[Direction], moves: Mapping[str, Direction]) -> list[str]:
    by_direction: dict[Direction, str] = {}
    for button, d in moves.items():
        by_direction.setdefault(tuple(d), button)  # type: ignore[arg-type]
    return [by_direction[d] for d in path]


def walk_result(walk: Mapping[str, Any], nav: NavState | None, report: ActionReport | None) -> str:
    """Where a move_to's walk ended, and why."""
    tx, ty = walk["target"]
    if nav is None:
        return "The walk ended."
    here = f"x={nav.x}, y={nav.y}"
    if nav.area != walk["area"]:
        return f"You entered area {nav.area}; you are at {here}."
    if (nav.x, nav.y) == (tx, ty):
        return f"Arrived at {here}."
    last = report.presses[-1] if report is not None and report.presses else None
    if last is not None and last.outcome == "blocked" and nav.moves.get(last.button):
        dx, dy = nav.moves[last.button]
        return (
            f"Blocked: the cell at x={nav.x + dx}, y={nav.y + dy} could not be entered. You "
            f"are at {here}; your map now marks it. Call move_to again to try another way."
        )
    if (report is not None and report.stopped == "not_free") or not nav.free:
        return f"Interrupted by text, a menu, a battle or a scripted scene; you are at {here}."
    if walk.get("cut"):
        return (
            f"Walked the first {len(walk['buttons'])} of {walk['route_length']} steps of the "
            f"route to x={tx}, y={ty} (at most {len(walk['buttons'])} per call); you are at "
            f"{here}. Call move_to again to go on."
        )
    return f"The walk ended at {here}, not at x={tx}, y={ty}."
