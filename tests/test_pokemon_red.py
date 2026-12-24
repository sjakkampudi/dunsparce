from pathlib import Path

from dunsparce.pokemon_red import REDS_HOUSE_2F, Pokemon, is_rom, read_state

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
    """Needs the ROM. Plays the intro, then checks memory reads and that input moves the player."""
    red.pyboy.game_wrapper.start_game(timer_div=0)
    start = read_state(red.pyboy)
    SCREENSHOT.parent.mkdir(exist_ok=True)
    SCREENSHOT.write_bytes(red.screenshot())

    assert start.map_id == REDS_HOUSE_2F
    assert start.party == []

    state = red.snapshot()
    moved = set()
    for direction in ("up", "down", "left", "right"):
        red.restore(state)
        for _ in range(2):  # the first press may only turn the player
            red.press(direction, hold=16, frames=40)
        now = read_state(red.pyboy)
        moved.add((now.x - start.x, now.y - start.y))
    assert moved - {(0, 0)}, "no direction moved the player"
