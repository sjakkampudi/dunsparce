"""Every memory address the Pokémon Red adapter reads. No other module may hold one.

A wrong address does not fail: it returns a plausible wrong number. Each address names its
symbol in the pret/pokered disassembly; every address below was checked against pret's
`pokered.sym` (the `symbols` branch) on 28 Dec 2026. `rom` tests in
tests/games/test_pokemon_red_rom.py show each read changing at a known point: map and
position by walking, party count and the event flags by a scripted route to the starter,
badges by the trainer card reacting to the badge byte.

Everything here is evaluator-only: the agent sees the screen, never these values.
"""

from __future__ import annotations

from dunsparce.core.protocols import MemoryReader

CUR_MAP = 0xD35E  # wCurMap: id of the map the player is on
Y_COORD = 0xD361  # wYCoord: player's tile row on the current map
X_COORD = 0xD362  # wXCoord: player's tile column on the current map
TILE_MAP = 0xC3A0  # wTileMap: the game's 20x18 copy of the screen's tiles, text included
PARTY_COUNT = 0xD163  # wPartyCount: Pokémon in the party, 0-6
OPTIONS = 0xD355  # wOptions: bits 0-2 text delay (1 fast, 3 medium, 5 slow), bit 7 animation off
OBTAINED_BADGES = 0xD356  # wObtainedBadges: one bit per badge, BIT_BOULDERBADGE = 0
EVENT_FLAGS = 0xD747  # wEventFlags: one bit per event; flag n is byte n // 8, bit n % 8

# Event flag numbers (pret/pokered constants/event_constants.asm).
EVENT_GOT_STARTER = 0x22
EVENT_OAK_GOT_PARCEL = 0x38  # the parcel has been delivered to Oak
EVENT_GOT_OAKS_PARCEL = 0x39  # the parcel has been picked up in the Viridian mart
EVENT_BEAT_BROCK = 0x77
BOULDER_BADGE_BIT = 0
TEXT_DELAY_MASK, TEXT_DELAY_FAST = 0b111, 0b001  # ram_constants.asm
BIT_BATTLE_ANIMATION = 7  # set: battle animations off

SCREEN_COLUMNS, SCREEN_ROWS = 20, 18

# Map ids (pret/pokered constants/map_constants.asm).
PALLET_TOWN = 0x00
REDS_HOUSE_1F = 0x25
REDS_HOUSE_2F = 0x26
VIRIDIAN_CITY = 0x01
PEWTER_CITY = 0x02
ROUTE_1 = 0x0C
OAKS_LAB = 0x28
VIRIDIAN_FOREST = 0x33
PEWTER_GYM = 0x36


def current_map(emu: MemoryReader) -> int:
    return emu.read(CUR_MAP)[0]


def position(emu: MemoryReader) -> tuple[int, int, int]:
    """(map id, x, y)."""
    return current_map(emu), emu.read(X_COORD)[0], emu.read(Y_COORD)[0]


def options(emu: MemoryReader) -> int:
    return emu.read(OPTIONS)[0]


def party_count(emu: MemoryReader) -> int:
    return emu.read(PARTY_COUNT)[0]


def badges(emu: MemoryReader) -> int:
    """The badge byte: bit 0 Boulder, bit 1 Cascade, ... bit 7 Earth."""
    return emu.read(OBTAINED_BADGES)[0]


def event(emu: MemoryReader, flag: int) -> bool:
    return bool(emu.read(EVENT_FLAGS + flag // 8)[0] & (1 << (flag % 8)))


def screen_text(emu: MemoryReader) -> list[str]:
    """The tile map decoded as text, one string per row. Only capitals, digits and spaces
    are decoded; every other tile becomes '·'. Used by the scripted intro route."""
    tiles = emu.read(TILE_MAP, SCREEN_COLUMNS * SCREEN_ROWS)
    rows = []
    for r in range(SCREEN_ROWS):
        row = tiles[r * SCREEN_COLUMNS : (r + 1) * SCREEN_COLUMNS]
        rows.append("".join(_char(t) for t in row))
    return rows


def _char(tile: int) -> str:
    if 0x80 <= tile <= 0x99:  # charmap.asm: "A" = $80
        return chr(ord("A") + tile - 0x80)
    if 0xF6 <= tile <= 0xFF:  # "0" = $F6
        return chr(ord("0") + tile - 0xF6)
    if tile == 0x7F:  # " "
        return " "
    return "·"
