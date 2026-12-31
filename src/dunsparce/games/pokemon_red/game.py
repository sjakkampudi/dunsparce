"""The Pokémon Red game adapter: ROM identity, privileged state, scenarios."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dunsparce.core.navigation import NavState
from dunsparce.core.protocols import MemoryReader
from dunsparce.core.types import Milestone, RomInfo, Scenario, StateFile, StateRecipe
from dunsparce.games.pokemon_red import memory, nav, states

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

    def nav(self, emu: MemoryReader) -> NavState:
        """The navigation contract: localization and the visible tiles (see nav.py)."""
        return nav.nav(emu)

    def state_recipes(self) -> Mapping[str, StateRecipe]:
        return states.RECIPES

    def scenarios(self) -> Mapping[str, Scenario]:
        bedroom = StateFile(Path("states/pokemon_red/bedroom.state"))
        brock_goal = "Win the Boulder Badge from Brock, the Gym Leader of Pewter City."
        # What a player knows from the box, the manual and the opening the state skips.
        at_home = (
            "A new game has just begun. You are in your bedroom, upstairs in your family's "
            "house in Pallet Town, the small town where you live. Pewter City is a different "
            "town; you do not start there."
        )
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
                briefing=at_home,
            ),
            "pokemon_red/brock": Scenario(
                id="pokemon_red/brock",
                game=self.id,
                start=bedroom,
                goal=brock_goal,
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
                briefing=at_home,
            ),
            # Navigation only: the starter and the rival battle are behind, Route 1 is ahead.
            # The goal is Brock's, as a player would be told; success is Viridian City.
            "pokemon_red/viridian": Scenario(
                id="pokemon_red/viridian",
                game=self.id,
                start=StateFile(Path("states/pokemon_red/route1_start.state")),
                goal=brock_goal,
                milestones=[
                    Milestone("route_1", lambda s: s["map_id"] == memory.ROUTE_1),
                    Milestone("viridian_city", lambda s: s["map_id"] == memory.VIRIDIAN_CITY),
                ],
                success="viridian_city",
                default_limits={"steps": 200},
                briefing=(
                    "You have your first Pokémon, from Professor Oak, and have just come out "
                    "of his lab in Pallet Town, the small town where you live. Pewter City is a "
                    "different town."
                ),
            ),
        }
