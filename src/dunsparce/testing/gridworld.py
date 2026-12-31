"""A grid-world fake: a tiny walking game that offers the navigation contract.

It proves the generic navigation code needs no real game. Two areas joined by a door, walls,
a one-way ledge (it can be jumped down, never climbed) and a sign that opens a text box.
Its geometry deliberately differs from any real game: 12-pixel cells, a 9x7 view with the
player in column 4, row 3.

Movement, like a typical top-down game: a direction press faces that way and steps if the
cell ahead can be entered; into a wall it only turns (or does nothing, if already facing
it). Stepping onto the ledge from above lands one cell beyond it. While the text box is
open, direction presses do nothing; A closes it. A facing the sign opens it.
"""

from __future__ import annotations

import hashlib
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from dunsparce.core.navigation import NavCell, NavState
from dunsparce.core.protocols import MemoryReader
from dunsparce.core.types import Milestone, PowerOn, RomInfo, Scenario, StateRecipe

BUTTONS = ("A", "B", "START", "SELECT", "UP", "DOWN", "LEFT", "RIGHT")
MOVES = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}

# '#' wall, '.' floor, ',' grass (walkable, looks different), 'v' ledge (enter moving down
# only, landing beyond it), 'S' sign (a wall that talks), 'D' door. Start: area 0, (2, 2).
AREAS = {
    0: (
        "##########",
        "#........#",
        "#..#..S..#",
        "#..#.....#",
        "#..#,,,,.#",
        "#vvvv,,,.#",
        "#........#",
        "#....D...#",
        "##########",
    ),
    1: (
        "#######",
        "#.....#",
        "#.#...#",
        "#.....#",
        "###D###",
    ),
}
DOORS = {(0, 5, 7): (1, 3, 3), (1, 3, 4): (0, 5, 6)}  # door cell -> arrival cell
START = (0, 2, 2)
WALKABLE = frozenset(".,vD")

CELL = 12
VIEW_COLUMNS, VIEW_ROWS = 9, 7
PLAYER_COLUMN, PLAYER_ROW = 4, 3
COLOURS = {
    "#": (40, 40, 40),
    ".": (220, 220, 200),
    ",": (120, 190, 90),
    "v": (160, 120, 60),
    "S": (200, 160, 40),
    "D": (90, 60, 160),
    " ": (0, 0, 0),
}

# Memory map.
AREA, X, Y, FACING, TEXT, HELD, FRAMES = range(7)
RAM_SIZE = 8
FACINGS = [(0, 1), (0, -1), (-1, 0), (1, 0)]  # stored as an index: down, up, left, right
_MAGIC = b"GRID1"


def cell_at(area: int, x: int, y: int) -> str:
    rows = AREAS[area]
    if 0 <= y < len(rows) and 0 <= x < len(rows[y]):
        return rows[y][x]
    return " "  # outside the area: nothing


class GridEmulator:
    name = "gridworld"
    version = "1"
    platform = "grid"
    buttons = BUTTONS
    capabilities = frozenset({"screen", "memory", "save_state"})

    def __init__(self) -> None:
        self.ram = bytearray(RAM_SIZE)
        self.loaded = False

    def load(self, rom: bytes) -> None:
        self.ram = bytearray(RAM_SIZE)
        self.ram[AREA], self.ram[X], self.ram[Y] = START
        self.loaded = True

    def run(self, frames: int, held: Collection[str] = ()) -> None:
        if not self.loaded:
            raise RuntimeError("no ROM loaded")
        unknown = set(held) - set(BUTTONS)
        if unknown:
            raise ValueError(f"unknown buttons: {sorted(unknown)}")
        mask = sum(1 << i for i, b in enumerate(BUTTONS) if b in held)
        for _ in range(frames):
            pressed = mask & ~self.ram[HELD]
            self.ram[HELD] = mask
            self.ram[FRAMES] = (self.ram[FRAMES] + 1) % 256
            for i, button in enumerate(BUTTONS):
                if pressed & (1 << i):
                    self._press(button)

    def _press(self, button: str) -> None:
        ram = self.ram
        if ram[TEXT]:
            if button == "A":
                ram[TEXT] = 0
            return
        area, x, y = ram[AREA], ram[X], ram[Y]
        if button == "A":
            dx, dy = FACINGS[ram[FACING]]
            if cell_at(area, x + dx, y + dy) == "S":
                ram[TEXT] = 1
            return
        if button not in MOVES:
            return
        dx, dy = MOVES[button]
        ram[FACING] = FACINGS.index((dx, dy))
        ahead = cell_at(area, x + dx, y + dy)
        if ahead not in WALKABLE or (ahead == "v" and (dx, dy) != (0, 1)):
            return
        x, y = x + dx, y + dy
        if ahead == "v":
            y += 1  # jump the ledge
        if (area, x, y) in DOORS:
            area, x, y = DOORS[(area, x, y)]
        ram[AREA], ram[X], ram[Y] = area, x, y

    def screen(self) -> Image.Image:
        image = Image.new("RGB", (VIEW_COLUMNS * CELL, VIEW_ROWS * CELL))
        draw = ImageDraw.Draw(image)
        area, x, y = self.ram[AREA], self.ram[X], self.ram[Y]
        for r in range(VIEW_ROWS):
            for c in range(VIEW_COLUMNS):
                tile = cell_at(area, x + c - PLAYER_COLUMN, y + r - PLAYER_ROW)
                box = (c * CELL, r * CELL, (c + 1) * CELL - 1, (r + 1) * CELL - 1)
                draw.rectangle(box, fill=COLOURS[tile])
        px, py = PLAYER_COLUMN * CELL, PLAYER_ROW * CELL
        draw.ellipse((px + 2, py + 2, px + CELL - 3, py + CELL - 3), fill=(200, 30, 30))
        if self.ram[TEXT]:
            draw.rectangle((0, image.height - 24, image.width - 1, image.height - 1), fill="white")
            draw.text((4, image.height - 20), "A SIGN.", fill="black")
        return image

    def read(self, address: int, length: int = 1) -> bytes:
        if address < 0 or address + length > RAM_SIZE:
            raise IndexError(f"address out of range: {address:#x}+{length}")
        return bytes(self.ram[address : address + length])

    def save_state(self) -> bytes:
        return _MAGIC + bytes(self.ram)

    def load_state(self, state: bytes) -> None:
        if not state.startswith(_MAGIC) or len(state) != len(_MAGIC) + RAM_SIZE:
            raise ValueError("not a grid-world state")
        self.ram = bytearray(state[len(_MAGIC) :])
        self.loaded = True

    def close(self) -> None:
        pass


class GridGame:
    """Walk through the door into the second area."""

    id = "gridworld"
    platform = "grid"
    rom_required = False
    resources_path: Path | None = None

    def identify(self, rom: bytes) -> RomInfo:
        return RomInfo(sha1=hashlib.sha1(rom).hexdigest(), title="grid world (no ROM)")

    def state(self, emu: MemoryReader) -> dict[str, Any]:
        area, x, y = emu.read(AREA, 3)
        return {"area": area, "x": x, "y": y}

    def nav(self, emu: MemoryReader) -> NavState:
        area, x, y, facing, text = emu.read(AREA, 5)
        free = not text
        cells: list[NavCell] = []
        if free:
            for r in range(VIEW_ROWS):
                for c in range(VIEW_COLUMNS):
                    cx, cy = x + c - PLAYER_COLUMN, y + r - PLAYER_ROW
                    cells.append(
                        NavCell(
                            x=cx,
                            y=cy,
                            kind=f"k{ord(cell_at(area, cx, cy)):02x}",
                            rect=(c * CELL, r * CELL, (c + 1) * CELL, (r + 1) * CELL),
                        )
                    )
        return NavState(
            area=area,
            x=x,
            y=y,
            facing=FACINGS[facing],
            free=free,
            cells=tuple(cells),
            moves=MOVES,
            turns_in_place=False,  # it only turns when the way is blocked
        )

    def state_recipes(self) -> Mapping[str, StateRecipe]:
        return {}

    def scenarios(self) -> Mapping[str, Scenario]:
        return {
            "gridworld/door": Scenario(
                id="gridworld/door",
                game=self.id,
                start=PowerOn(),
                goal="Go through the door.",
                milestones=[Milestone("inside", lambda s: s["area"] == 1)],
                success="inside",
                default_limits={"steps": 50},
                briefing="You start in the larger of two rooms.",
            )
        }
