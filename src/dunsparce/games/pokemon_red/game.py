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
        return {
            "map_id": map_id,
            "x": x,
            "y": y,
            "party_count": memory.party_count(emu),
            "badges": memory.badges(emu),
            "got_starter": memory.event(emu, memory.EVENT_GOT_STARTER),
            "got_parcel": memory.event(emu, memory.EVENT_GOT_OAKS_PARCEL),
            "delivered_parcel": memory.event(emu, memory.EVENT_OAK_GOT_PARCEL),
            "beat_brock": memory.event(emu, memory.EVENT_BEAT_BROCK),
        }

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
            ),
            "pokemon_red/brock": Scenario(
                id="pokemon_red/brock",
                game=self.id,
                start=bedroom,
                goal="Win the Boulder Badge from Brock, the Gym Leader of Pewter City.",
                # Map milestones hold from the first frame on the new map; map changes write
                # the map id before the position (design §15), which these do not read.
                milestones=[
                    Milestone("starter", lambda s: s["got_starter"] and s["party_count"] >= 1),
                    Milestone("viridian_city", lambda s: s["map_id"] == memory.VIRIDIAN_CITY),
                    Milestone("got_parcel", lambda s: s["got_parcel"]),
                    Milestone("delivered_parcel", lambda s: s["delivered_parcel"]),
                    Milestone("viridian_forest", lambda s: s["map_id"] == memory.VIRIDIAN_FOREST),
                    Milestone("pewter_city", lambda s: s["map_id"] == memory.PEWTER_CITY),
                    Milestone(
                        "boulder_badge",
                        lambda s: bool(s["badges"] & (1 << memory.BOULDER_BADGE_BIT)),
                    ),
                ],
                success="boulder_badge",
                default_limits={"steps": 3000},
            ),
        }
