"""Pokémon Red adapter tests that need no ROM."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from dunsparce.core.config import ConfigError, apply_overrides, assemble, load_toml
from dunsparce.games.pokemon_red import memory
from dunsparce.games.pokemon_red.game import PokemonRed

ROOT = Path(__file__).resolve().parents[2]


class Memory:
    def __init__(self, values: dict[int, int]) -> None:
        self.values = values

    def read(self, address: int, length: int = 1) -> bytes:
        return bytes(self.values.get(address + i, 0x7F) for i in range(length))


def test_rejects_other_roms() -> None:
    with pytest.raises(ValueError, match="unsupported ROM"):
        PokemonRed().identify(b"not pokemon")


def test_state_and_milestones() -> None:
    game = PokemonRed()
    zeros = {memory.PARTY_COUNT: 0, memory.OBTAINED_BADGES: 0}
    zeros |= {memory.EVENT_FLAGS + i: 0 for i in range(32)}
    emu = Memory(
        zeros | {memory.CUR_MAP: memory.REDS_HOUSE_1F, memory.X_COORD: 7, memory.Y_COORD: 1}
    )
    state = game.state(emu)
    assert state == {
        "map_id": 0x25,
        "x": 7,
        "y": 1,
        "party_count": 0,
        "badges": 0,
        "got_starter": False,
        "got_parcel": False,
        "delivered_parcel": False,
        "beat_brock": False,
    }
    scenario = game.scenarios()["pokemon_red/exit_house"]
    reached = [m.name for m in scenario.milestones if m.predicate(state)]
    assert reached == ["downstairs"]
    assert scenario.success == "pallet_town"


def test_screen_text_decoding() -> None:
    # "NEW GAME" in the game's charmap, starting at row 1, column 2.
    word = [0x8D, 0x84, 0x96, 0x7F, 0x86, 0x80, 0x8C, 0x84]
    values = {memory.TILE_MAP + 20 + 2 + i: t for i, t in enumerate(word)}
    rows = memory.screen_text(Memory(values))
    assert rows[1].startswith("  NEW GAME")
    assert len(rows) == 18 and all(len(r) == 20 for r in rows)


def red_config(**changes: object) -> dict:
    raw = load_toml(ROOT / "experiments" / "red_exit_house_scripted.toml")
    raw = copy.deepcopy(raw)
    apply_overrides(raw, [f"{k}={v}" for k, v in changes.items()])
    return raw


def test_missing_rom_is_a_clear_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DUNSPARCE_ROM", raising=False)
    with pytest.raises(ConfigError) as exc:
        assemble(red_config(), base_dir=tmp_path)
    assert any("ROM not found" in p and "roms/pokemon_red.gb" in p for p in exc.value.problems)
    assert any(
        "start state not found" in p and "state build pokemon_red/bedroom" in p
        for p in exc.value.problems
    )


def test_wrong_rom_is_a_clear_error(tmp_path: Path) -> None:
    rom = tmp_path / "other.gb"
    rom.write_bytes(b"\0" * 1024)
    with pytest.raises(ConfigError) as exc:
        assemble(red_config(**{"rom.path": f'"{rom}"'}), base_dir=tmp_path)
    assert any("unsupported ROM" in p for p in exc.value.problems)


def test_red_experiments_name_real_components() -> None:
    for name in ("red_exit_house_scripted.toml", "red_exit_house_random.toml"):
        raw = load_toml(ROOT / "experiments" / name)
        assert raw["scenario"] == "pokemon_red/exit_house"
        assert raw["emulator"]["type"] == "pyboy"


def test_event_flag_bits() -> None:
    # Flag n lives in byte wEventFlags + n // 8, bit n % 8 (pret macros/scripts/events.asm).
    emu = Memory({memory.EVENT_FLAGS + 0x22 // 8: 1 << (0x22 % 8)})
    assert memory.event(emu, memory.EVENT_GOT_STARTER)
    assert not memory.event(emu, memory.EVENT_GOT_STARTER + 1)
    assert (memory.EVENT_FLAGS + memory.EVENT_BEAT_BROCK // 8, memory.EVENT_BEAT_BROCK % 8) == (
        0xD755,
        7,
    )


def test_brock_milestones() -> None:
    game = PokemonRed()
    scenario = game.scenarios()["pokemon_red/brock"]
    base = {
        "map_id": memory.REDS_HOUSE_2F,
        "x": 3,
        "y": 6,
        "party_count": 0,
        "badges": 0,
        "got_starter": False,
        "got_parcel": False,
        "delivered_parcel": False,
        "beat_brock": False,
    }

    def reached(**changes: object) -> list[str]:
        state = base | changes
        return [m.name for m in scenario.milestones if m.predicate(state)]

    assert reached() == []
    assert reached(got_starter=True, party_count=1) == ["starter"]
    assert reached(map_id=memory.VIRIDIAN_FOREST) == ["viridian_forest"]
    assert reached(delivered_parcel=True) == ["delivered_parcel"]
    assert reached(badges=0b10) == []  # Cascade without Boulder
    assert reached(badges=0b1) == ["boulder_badge"]
    assert scenario.success == "boulder_badge"
    assert [m.name for m in scenario.milestones] == [
        "starter",
        "viridian_city",
        "got_parcel",
        "delivered_parcel",
        "viridian_forest",
        "pewter_city",
        "boulder_badge",
    ]
