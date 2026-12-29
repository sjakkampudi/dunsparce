"""What the player has already seen: doors, and text that keeps coming back.

It only ever repeats back things the agent was shown: no knowledge of the game is added.
Every text run keeps one for the viewer. With `remarks` on, the agent is told as well."""

from collections import Counter, defaultdict
from typing import Any

from pyboy import PyBoy

from dunsparce import red_memory
from dunsparce.red_memory import Position
from dunsparce.red_view import map_name

Square = tuple[int, int]


class Journal:
    def __init__(self, *, remarks: bool = False) -> None:
        self.remarks = remarks
        self.turn = 0  # which model reply the entries being written belong to
        self.entries: list[dict[str, Any]] = []
        self.heard: Counter[tuple[int, str]] = Counter()
        self.doors: defaultdict[int, set[Square]] = defaultdict(set)
        self.used: defaultdict[int, set[Square]] = defaultdict(set)

    def write(self, kind: str, map_id: int, **details: object) -> None:
        entry = {"turn": self.turn, "kind": kind, "place": map_name(map_id)}
        self.entries.append(entry | details)

    def look(self, pyboy: PyBoy) -> None:
        """Note the doors on screen: the 10x9 squares of the text map."""
        here = red_memory.position(pyboy)
        for x, y in red_memory.warps(pyboy):
            near = -4 <= x - here.x <= 5 and -4 <= y - here.y <= 4
            if near and (x, y) not in self.doors[here.map_id]:
                self.doors[here.map_id].add((x, y))
                self.write("door", here.map_id, x=x, y=y)

    def travel(self, start: Position, end: Position) -> None:
        """Note that the player changed maps, using any door on or beside either end."""
        for here in (start, end):
            for x, y in sorted(self.doors[here.map_id] - self.used[here.map_id]):
                if abs(x - here.x) + abs(y - here.y) <= 1:
                    self.used[here.map_id].add((x, y))
                    self.write("used", here.map_id, x=x, y=y)

    def hear(self, map_id: int, text: str) -> str | None:
        """Note some dialogue. Returns a remark if it has been heard here before."""
        self.heard[map_id, text] += 1
        times = self.heard[map_id, text]
        self.write("heard", map_id, text=text, times=times)
        if times == 1 or not self.remarks:
            return None
        remark = f"You have now read this {times} times here, and it has not changed."
        return " ".join(filter(None, [remark, self.unopened(map_id)]))

    def unopened(self, map_id: int) -> str | None:
        """The doors seen on this map and not used yet."""
        doors = sorted(self.doors[map_id] - self.used[map_id])
        if not doors:
            return None
        places = "; ".join(f"x={x} y={y}" for x, y in doors)
        return f"Doors you have seen here but not used: {places}."
