from dunsparce.emulator import Emulator


def test_press_reaches_the_game_and_is_released(emulator):
    emulator.pyboy.button("a", delay=8)
    emulator.wait(4)
    assert emulator.pyboy.memory[0xC000] == 1
    emulator.wait(20)
    assert emulator.pyboy.memory[0xC000] == 0


def test_same_state_and_inputs_replay_in_a_fresh_instance(emulator, cartridge):
    state = emulator.snapshot()

    def replay(target, wait):
        target.restore(state)
        target.wait(wait)
        target.press("a")
        return target.snapshot()

    with Emulator(cartridge) as fresh:
        assert replay(emulator, 5) == replay(fresh, 5)
    assert replay(emulator, 5) != replay(emulator, 6)


def test_emulator_ignores_and_preserves_saves(cartridge):
    save = cartridge.with_name(cartridge.name + ".ram")
    save.write_bytes(b"player's save")
    with Emulator(cartridge) as emulator:
        emulator.wait(1)
    assert save.read_bytes() == b"player's save"


def test_screenshot_is_a_png_and_does_not_advance_the_game(emulator):
    before = emulator.snapshot()
    assert emulator.screenshot().startswith(b"\x89PNG")
    assert emulator.snapshot() == before
