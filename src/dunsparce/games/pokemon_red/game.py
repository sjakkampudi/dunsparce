"""The Pokémon Red game adapter: ROM identity, privileged state, scenarios."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dunsparce.core.protocols import MemoryReader
from dunsparce.core.types import Milestone, RomInfo, Scenario, StateFile, StateRecipe
from dunsparce.games.pokemon_red import memory, states

# Pokémon Red (USA, Europe), the revision the pret/pokered disassembly documents.
SUPPORTED_SHA1 = "ea9bcae617fdf159b045185467ae58b2e4a48b9a"


class PokemonRed:
    id = "pokemon_red"
    platform = "gb"
    rom_required = True
    resources_path: Path | None = Path(__file__).parent / "resources"

    def identify(self, rom: bytes) -> RomInfo:
        digest = hashlib.sha1(rom).hexdigest()
        if digest != SUPPORTED_SHA1:
            raise ValueError(
                f"unsupported ROM (SHA-1 {digest}); only Pokémon Red (USA, Europe) "
                f"with SHA-1 {SUPPORTED_SHA1} is supported"
            )
        title = rom[0x134:0x144].split(b"\0")[0].decode("ascii", "replace")
        return RomInfo(sha1=digest, title=title)

    def state(self, emu: MemoryReader) -> dict[str, Any]:
        map_id, x, y = memory.position(emu)
        return {"map_id": map_id, "x": x, "y": y}

    def state_recipes(self) -> Mapping[str, StateRecipe]:
        return states.RECIPES

    def scenarios(self) -> Mapping[str, Scenario]:
        bedroom = StateFile(Path("states/pokemon_red/bedroom.state"))
        return {
            "pokemon_red/exit_house": Scenario(
                id="pokemon_red/exit_house",
                game=self.id,
                start=bedroom,
                goal="Leave your house and step outside into Pallet Town.",
                milestones=[
                    Milestone("downstairs", lambda s: s["map_id"] == memory.REDS_HOUSE_1F),
                    Milestone("pallet_town", lambda s: s["map_id"] == memory.PALLET_TOWN),
                ],
                success="pallet_town",
                default_limits={"steps": 100},
            )
        }
