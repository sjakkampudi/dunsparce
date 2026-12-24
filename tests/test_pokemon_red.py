from pathlib import Path

from dunsparce.cli import ROM_PATH
from dunsparce.hunt import attempts, replay
from dunsparce.pokemon_red import Pokemon, is_rom, read_state
from dunsparce.starter import REDS_HOUSE_2F, new_game

SCREENSHOT = Path(__file__).parents[1] / "artifacts" / "new_game.png"


def test_shiny_matches_the_gen_2_rule():
    def rule(dvs):
        attack, *others = (dvs >> 12, dvs >> 8 & 15, dvs >> 4 & 15, dvs & 15)
        return others == [10, 10, 10] and attack in (2, 3, 6, 7, 10, 11, 14, 15)

    for dvs in range(0x10000):
        mon = Pokemon.model_construct(dvs=dvs)
        assert mon.shiny == rule(dvs), hex(dvs)


def test_read_state(emulator):
    memory = emulator.pyboy.memory
    memory[0xD35E], memory[0xD361], memory[0xD362] = 0x28, 3, 7
    memory[0xD163], memory[0xD16B], memory[0xD18C] = 1, 0xB0, 5
    memory[0xD186], memory[0xD187] = 0xFA, 0xAA

    state = read_state(emulator.pyboy)

    assert (state.map_id, state.x, state.y) == (0x28, 7, 3)
    assert len(state.party) == 1
    mon = state.party[0]
    assert (mon.species_id, mon.level, mon.dvs, mon.shiny) == (0xB0, 5, 0xFAAA, True)


def test_is_rom_rejects_other_files(cartridge):
    assert not is_rom(cartridge)
    assert not is_rom(cartridge.with_name("missing.gb"))


def test_new_game_on_the_real_rom(red):
    """Needs the ROM. Plays the intro and takes the first step in the bedroom."""
    new_game(red)
    SCREENSHOT.parent.mkdir(exist_ok=True)
    SCREENSHOT.write_bytes(red.screenshot())

    state = read_state(red.pyboy)
    assert (state.map_id, state.x, state.y) == (REDS_HOUSE_2F, 4, 6)
    assert state.party == []


def test_known_shiny_replays_from_power_on(red):
    """Found by `uv run hunt charmander`. Fails if input timing or PyBoy's emulation changes."""
    mon = replay(red, "charmander", 18524)
    assert (mon.level, mon.dvs, mon.shiny) == (5, 0x6AAA, True)


def test_search_agrees_with_replay(red):
    wait, found = list(attempts(ROM_PATH, "squirtle", limit=4, workers=1))[-1]
    assert wait == 3
    assert replay(red, "squirtle", wait) == found
