"""What the player has already seen, so the agent can be told when it repeats itself.

It only ever repeats back things the agent was shown: no knowledge of the game is added."""

from collections import Counter, defaultdict

from pyboy import PyBoy

from dunsparce import red_memory
from dunsparce.red_memory import Position

Square = tuple[int, int]


class Journal:
    def __init__(self) -> None:
        self.heard: Counter[tuple[int, str]] = Counter()
        self.doors: defaultdict[int, set[Square]] = defaultdict(set)
        self.used: defaultdict[int, set[Square]] = defaultdict(set)

    def look(self, pyboy: PyBoy) -> None:
        """Note the doors on screen: the 10x9 squares of the text map."""
        here = red_memory.position(pyboy)
        self.doors[here.map_id] |= {
            (x, y)
            for x, y in red_memory.warps(pyboy)
            if -4 <= x - here.x <= 5 and -4 <= y - here.y <= 4
        }

    def left(self, before: Position) -> None:
        """Note that the player left a map from this square, by a door on or beside it."""
        self.used[before.map_id] |= {
            (x, y)
            for x, y in self.doors[before.map_id]
            if abs(x - before.x) + abs(y - before.y) <= 1
        }

    def hear(self, map_id: int, text: str) -> str | None:
        """Note some dialogue. Returns a remark if it has been heard here before."""
        self.heard[map_id, text] += 1
        times = self.heard[map_id, text]
        if times == 1:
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
