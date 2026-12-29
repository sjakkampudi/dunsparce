"""The screen as a PNG, nearest-neighbour upscaled. What a person holding the console sees.

With `grid = true` it also draws the game's walking grid over the picture, with each
column's x along the top edge and each row's y along the left edge, so a position the model
sees can be named by coordinate. The drawing is generic: it uses only the cell rectangles and
coordinates from the game's navigation state, and only while the player is free to walk;
text, menu and battle screens stay unmarked.
"""

from __future__ import annotations

import io
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from dunsparce.core.navigation import CAPABILITY, NavState, nav_reader
from dunsparce.core.protocols import Emulator, Game
from dunsparce.core.types import Part, PartSpec

LINE = (255, 0, 64, 110)  # thin, translucent
LABEL_TEXT = (255, 255, 255, 255)
LABEL_BOX = (0, 0, 0, 170)


@dataclass(frozen=True)
class Label:
    axis: str  # "x" (along the top edge) or "y" (along the left edge)
    text: str
    box: tuple[int, int, int, int]  # where it is drawn, in output pixels
    cell: tuple[int, int, int, int]  # the scaled rectangle of the cell it labels


def grid_labels(state: NavState, scale: int) -> list[Label]:
    """One x label per column, in the top row of cells, and one y label per row, in the left
    column. Boxes are centred on the cell's top edge (x) or left edge (y)."""
    if not state.cells:
        return []
    top = min(c.rect[1] for c in state.cells)
    left = min(c.rect[0] for c in state.cells)
    size = _font_size(state, scale)
    labels = []
    for cell in state.cells:
        rect = tuple(v * scale for v in cell.rect)
        cx = (rect[0] + rect[2]) // 2
        cy = (rect[1] + rect[3]) // 2
        if cell.rect[1] == top:
            text = str(cell.x)
            w = _text_width(text, size)
            labels.append(
                Label(
                    "x", text, (cx - w // 2 - 2, rect[1], cx + w // 2 + 2, rect[1] + size + 2), rect
                )
            )
        if cell.rect[0] == left:
            text = str(cell.y)
            w = _text_width(text, size)
            labels.append(
                Label(
                    "y",
                    text,
                    (rect[0], cy - size // 2 - 1, rect[0] + w + 4, cy + size // 2 + 1),
                    rect,
                )
            )
    return labels


def draw_grid(image: Image.Image, state: NavState, scale: int) -> Image.Image:
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for cell in state.cells:
        l, t, r, b = (v * scale for v in cell.rect)
        draw.rectangle((l, t, r - 1, b - 1), outline=LINE, width=1)
    font = ImageFont.load_default(size=_font_size(state, scale))
    for label in grid_labels(state, scale):
        draw.rectangle(label.box, fill=LABEL_BOX)
        draw.text((label.box[0] + 2, label.box[1]), label.text, fill=LABEL_TEXT, font=font)
    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def _font_size(state: NavState, scale: int) -> int:
    cell = min(c.rect[2] - c.rect[0] for c in state.cells) * scale
    return max(9, min(16, cell // 3))


def _text_width(text: str, size: int) -> int:
    return int(ImageFont.load_default(size=size).getlength(text))


class ScreenObservation:
    id = "screen"
    parts: Mapping[str, PartSpec] = {"screen": PartSpec(kind="image", visibility="human")}

    def __init__(self, scale: int = 3, grid: bool = False) -> None:
        if not 1 <= scale <= 8:
            raise ValueError("scale must be between 1 and 8")
        self.scale = scale
        self.grid = grid
        self.requires = frozenset({"screen", CAPABILITY} if grid else {"screen"})

    @property
    def assistance(self) -> Mapping[str, Any] | None:
        """Recorded in run.json when an aid is drawn on the screen."""
        return {"grid": True} if self.grid else None

    def observe(self, emu: Emulator, game: Game) -> Mapping[str, Part]:
        image = emu.screen().convert("RGB")
        if self.scale != 1:
            size = (image.width * self.scale, image.height * self.scale)
            image = image.resize(size, Image.Resampling.NEAREST)
        if self.grid:
            reader = nav_reader(game)
            state = reader(emu) if reader is not None else None
            if state is not None and state.free and state.cells:
                image = draw_grid(image, state, self.scale)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", optimize=False)
        return {
            "screen": Part(
                kind="image", data=buffer.getvalue(), visibility="human", source="screen"
            )
        }
