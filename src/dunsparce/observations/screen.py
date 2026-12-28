"""The screen as a PNG, nearest-neighbour upscaled. What a person holding the console sees."""

from __future__ import annotations

import io
from collections.abc import Mapping

from PIL import Image

from dunsparce.core.protocols import Emulator, Game
from dunsparce.core.types import Part, PartSpec


class ScreenObservation:
    id = "screen"
    requires = frozenset({"screen"})
    parts: Mapping[str, PartSpec] = {"screen": PartSpec(kind="image", visibility="human")}

    def __init__(self, scale: int = 3) -> None:
        if not 1 <= scale <= 8:
            raise ValueError("scale must be between 1 and 8")
        self.scale = scale

    def observe(self, emu: Emulator, game: Game) -> Mapping[str, Part]:
        image = emu.screen().convert("RGB")
        if self.scale != 1:
            size = (image.width * self.scale, image.height * self.scale)
            image = image.resize(size, Image.Resampling.NEAREST)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", optimize=False)
        return {
            "screen": Part(
                kind="image", data=buffer.getvalue(), visibility="human", source="screen"
            )
        }
