"""A map learned from play (docs/NAVIGATION_PLAN.md, N5). Generic: it is fed only by the
game's `NavState` and the press outcomes of the agent's own actions.

Per area it stores, for each cell seen: its kind, whether the player has stood on it, and per
direction of entry whether an attempt entered it or was blocked. Whether an untried cell can
be entered is guessed from cells of the same kind (exact match on kind) that were tried:
counted per kind and direction over every area, from the cells' own marks. Standing on a cell
clears its blocked marks, so something that was only in the way for a while stops counting.

Exits: a press that changes the area records the cell and direction it left from and the area
and cell it arrived at. The cell ahead is not marked as entered: past an exit mat it is the
blank edge of the room, and marking it would make that look walkable.

Routes use only cells known or guessed to be walkable: stood on, entered from that side, or
untried but of a kind only ever entered. Untried cells of unclear kind, and cells never seen,
are never on a route; the goal itself may be any cell seen and not known to block.
"""

from __future__ import annotations

import heapq
from collections import Counter
from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from dunsparce.core.navigation import FACING_WORDS, ActionReport, Direction, NavState

Cell = tuple[int, int]

LEGEND = (
    "@ you, . stood on or entered, # blocked when you tried it, "
    "% entered from one side but blocked from another, "
    "+ untried but cells that look like it could be entered, "
    "x untried but cells that look like it have only blocked, "
    "? untried and unclear, > a known exit, blank never seen"
)
STUB = "[the map from this turn is omitted; the newest turn has the current map]"
HEADER = "Map learned from your moves"


@dataclass
class Tile:
    kind: str | None = None
    stood: bool = False
    entered: set[Direction] = field(default_factory=set)
    blocked: set[Direction] = field(default_factory=set)
    jumps: dict[Direction, Cell] = field(default_factory=dict)  # entering this way lands there

    def to_json(self) -> list[Any]:
        return [
            self.kind,
            self.stood,
            sorted(map(list, self.entered)),
            sorted(map(list, self.blocked)),
            sorted([*d, *cell] for d, cell in self.jumps.items()),
        ]

    @classmethod
    def from_json(cls, data: list[Any]) -> Tile:
        return cls(
            data[0],
            data[1],
            {(d[0], d[1]) for d in data[2]},
            {(d[0], d[1]) for d in data[3]},
            {(j[0], j[1]): (j[2], j[3]) for j in (data[4] if len(data) > 4 else [])},
        )


@dataclass(frozen=True)
class Exit:
    area: Hashable
    x: int
    y: int
    direction: Direction
    to_area: Hashable
    to_x: int
    to_y: int


class NavMap:
    def __init__(self, min_evidence: int = 2) -> None:
        if min_evidence < 1:
            raise ValueError("min_evidence must be at least 1")
        self.min_evidence = min_evidence  # tried cells of a kind needed before guessing
        self.areas: dict[Hashable, dict[Cell, Tile]] = {}
        self.exits: dict[tuple[Hashable, int, int, Direction], Exit] = {}
        self.moves: dict[str, Direction] = {}

    # -- updating --------------------------------------------------------------------------

    def update(self, state: NavState | None, report: ActionReport | None) -> None:
        """One turn: merge what is visible, then apply the last action's press outcomes."""
        if state is not None:
            self.moves.update(state.moves)
            if state.free:
                area = self._area(state.area)
                for cell in state.cells:
                    area.setdefault((cell.x, cell.y), Tile()).kind = cell.kind
        if report is not None:
            for press in report.presses:
                self._apply(press.button, press.outcome, press.before, press.after)
        if state is not None and state.free:
            self._stand(state.area, state.x, state.y)

    def _apply(self, button: str, outcome: str | None, before: Any, after: Any) -> None:
        if outcome not in ("moved", "blocked") or before is None or button not in self.moves:
            return  # a turn on the spot says nothing about the cell ahead
        dx, dy = self.moves[button]
        area, x, y = before
        ahead = self._area(area).setdefault((x + dx, y + dy), Tile())
        if outcome == "blocked":
            ahead.blocked.add((dx, dy))
            return
        to_area, to_x, to_y = after
        if to_area != area:
            self.exits[(area, x, y, (dx, dy))] = Exit(area, x, y, (dx, dy), to_area, to_x, to_y)
        else:
            ahead.entered.add((dx, dy))  # a jump over two cells is still one entry
            if (to_x, to_y) != (x + dx, y + dy):
                ahead.jumps[(dx, dy)] = (to_x, to_y)
        self._stand(to_area, to_x, to_y)

    def _stand(self, area: Hashable, x: int, y: int) -> None:
        tile = self._area(area).setdefault((x, y), Tile())
        tile.stood = True
        tile.blocked.clear()

    def _area(self, area: Hashable) -> dict[Cell, Tile]:
        return self.areas.setdefault(area, {})

    # -- reading ---------------------------------------------------------------------------

    def kind_counts(self) -> dict[tuple[str, Direction], Counter[str]]:
        """Per kind and direction of entry: cells entered and cells blocked."""
        counts: dict[tuple[str, Direction], Counter[str]] = {}
        for tiles in self.areas.values():
            for tile in tiles.values():
                if tile.kind is None:
                    continue
                for d in tile.entered:
                    counts.setdefault((tile.kind, d), Counter())["entered"] += 1
                for d in tile.blocked:
                    counts.setdefault((tile.kind, d), Counter())["blocked"] += 1
        return counts

    def guesses(self) -> dict[str, str]:
        """Per kind with enough evidence: "+" only ever entered, "x" only ever blocked, "?"
        both."""
        totals: dict[str, Counter[str]] = {}
        for (kind, _), counter in self.kind_counts().items():
            totals.setdefault(kind, Counter()).update(counter)
        out = {}
        for kind, counter in totals.items():
            if counter["entered"] + counter["blocked"] < self.min_evidence:
                continue
            out[kind] = "+" if not counter["blocked"] else "x" if not counter["entered"] else "?"
        return out

    def route(
        self,
        area: Hashable,
        start: Cell,
        goal: Cell,
        costs: Mapping[str, int],
    ) -> list[Direction] | None:
        """The cheapest route (Dijkstra) over cells known or guessed to be walkable, as
        directions to press. None when there is no such route."""
        tiles = self.areas.get(area, {})
        directions = sorted(set(self.moves.values()))
        counts = self.kind_counts()
        guesses = self.guesses()

        def enter(cell: Cell, d: Direction) -> tuple[int, Cell] | None:
            """Cost and landing cell of entering `cell` going `d`; None if not walkable."""
            tile = tiles.get(cell)
            if tile is None or d in tile.blocked:
                return None
            land = tile.jumps.get(d, cell)
            if tile.stood or d in tile.entered:  # walked, even if never seen on a screenshot
                return costs["stood"], land
            if tile.kind is None:
                return None
            if cell == goal:
                return costs["enterable"], land  # a seen destination may be tried
            own = counts.get((tile.kind, d), Counter())
            if own["entered"] + own["blocked"] >= self.min_evidence:
                mark = "+" if not own["blocked"] else "x" if not own["entered"] else "?"
            else:
                mark = guesses.get(tile.kind, "?")
            if tile.blocked and mark != "+":
                mark = "x"  # blocked from another side, never entered
            return (costs["enterable"], land) if mark == "+" else None

        best = {start: 0}
        came: dict[Cell, tuple[Cell, Direction]] = {}
        # Dijkstra: a jump covers two cells in one step, so distance is no safe lower bound.
        queue = [(0, start)]
        while queue:
            cost, cell = heapq.heappop(queue)
            if cell == goal:
                path: list[Direction] = []
                while cell != start:
                    cell, d = came[cell]
                    path.append(d)
                return path[::-1]
            if cost > best.get(cell, cost):
                continue
            for d in directions:
                entry = enter((cell[0] + d[0], cell[1] + d[1]), d)
                if entry is None:
                    continue
                step, land = entry
                total = cost + step
                if total < best.get(land, total + 1):
                    best[land] = total
                    came[land] = (cell, d)
                    heapq.heappush(queue, (total, land))
        return None

    def symbol(self, area: Hashable, x: int, y: int, guesses: Mapping[str, str]) -> str:
        tile = self.areas.get(area, {}).get((x, y))
        if any((e.area, e.x, e.y) == (area, x, y) for e in self.exits.values()):
            return ">"
        if tile is None:
            return " "
        if tile.stood:
            return "."
        if tile.entered and tile.blocked:
            return "%"
        if tile.entered:
            return "."
        if tile.blocked:
            return "#"
        if tile.kind is None:
            return " "
        return guesses.get(tile.kind, "?")

    def area_exits(self, area: Hashable) -> list[Exit]:
        return sorted(
            (e for e in self.exits.values() if e.area == area),
            key=lambda e: (e.y, e.x, e.direction),
        )

    def render(self, state: NavState, width: int, height: int) -> str:
        guesses = self.guesses()
        xs = range(state.x - width // 2, state.x + width // 2 + 1)
        ys = range(state.y - height // 2, state.y + height // 2 + 1)
        cw = max(len(str(v)) for v in (xs[0], xs[-1])) + 1
        yw = max(len(str(v)) for v in (ys[0], ys[-1]))
        lines = [
            f"{HEADER} (area {state.area}; x across the top, y down the side):",
            " " * yw + "".join(str(x).rjust(cw) for x in xs),
        ]
        for y in ys:
            row = []
            for x in xs:
                mark = (
                    "@" if (x, y) == (state.x, state.y) else self.symbol(state.area, x, y, guesses)
                )
                row.append(mark.rjust(cw))
            lines.append(str(y).rjust(yw) + "".join(row).rstrip())
        lines.append(f"Legend: {LEGEND}.")
        exits = self.area_exits(state.area)
        if exits:
            lines.append("Known exits from this area:")
            for e in exits:
                lines.append(
                    f"- from x={e.x}, y={e.y} going {FACING_WORDS.get(e.direction, e.direction)}: "
                    f"to area {e.to_area} at x={e.to_x}, y={e.to_y}"
                )
        else:
            lines.append("Known exits from this area: none yet.")
        arrivals = sorted(
            (e for e in self.exits.values() if e.to_area == state.area),
            key=lambda e: (e.to_y, e.to_x),
        )
        if arrivals:
            lines.append("Ways into this area you have used:")
            for e in arrivals:
                lines.append(
                    f"- arrived at x={e.to_x}, y={e.to_y} from area {e.area} "
                    f"(left from x={e.x}, y={e.y} going "
                    f"{FACING_WORDS.get(e.direction, e.direction)})"
                )
        return "\n".join(lines)

    # -- persistence -----------------------------------------------------------------------

    def to_json(self) -> dict[str, Any]:
        return {
            "min_evidence": self.min_evidence,
            "moves": {b: list(d) for b, d in self.moves.items()},
            "areas": [
                [area, [[x, y, *tile.to_json()] for (x, y), tile in sorted(tiles.items())]]
                for area, tiles in self.areas.items()
            ],
            "exits": [
                [e.area, e.x, e.y, list(e.direction), e.to_area, e.to_x, e.to_y]
                for e in self.exits.values()
            ],
        }

    @classmethod
    def from_json(cls, data: Mapping[str, Any]) -> NavMap:
        out = cls(data["min_evidence"])
        out.moves = {b: (d[0], d[1]) for b, d in data["moves"].items()}
        for area, tiles in data["areas"]:
            out.areas[area] = {(t[0], t[1]): Tile.from_json(t[2:]) for t in tiles}
        for a, x, y, d, ta, tx, ty in data["exits"]:
            e = Exit(a, x, y, (d[0], d[1]), ta, tx, ty)
            out.exits[(a, x, y, e.direction)] = e
        return out


def replace_maps(content: Iterable[Any]) -> list[Any]:
    """A turn's message content with its map replaced by a one-line stub."""
    return [STUB if isinstance(c, str) and c.startswith(HEADER) else c for c in content]
