"""The game's navigation state as a privileged observation part.

Generic: it carries whatever the game's `nav` reports (see `dunsparce.core.navigation`).
Agents use it for their navigation aids (a position line, a learned map, routing) and do not
show it raw to a model.
"""

from __future__ import annotations

from collections.abc import Mapping

from dunsparce.core.navigation import CAPABILITY, nav_reader
from dunsparce.core.protocols import Emulator, Game
from dunsparce.core.types import Part, PartSpec


class NavObservation:
    id = "nav"
    requires = frozenset({CAPABILITY})
    parts: Mapping[str, PartSpec] = {"nav": PartSpec(kind="json", visibility="privileged")}

    def observe(self, emu: Emulator, game: Game) -> Mapping[str, Part]:
        reader = nav_reader(game)
        state = reader(emu) if reader is not None else None
        data = None if state is None else state.to_json()
        return {"nav": Part(kind="json", data=data, visibility="privileged", source="nav")}
