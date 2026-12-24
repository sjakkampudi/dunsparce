---
name: verify
description: Verify a change to dunsparce works. Use after editing emulator, game, tool or bootstrap code, and before committing or claiming something works.
---

# Verify

1. Run `uv run pytest`.
2. Read the skip summary. If `test_new_game_on_the_real_rom` was skipped, nothing has been checked against Pokémon Red. Run `uv run bootstrap`; if it finds no ROM, ask the developer for theirs (`--rom path`). Never download one.
3. With the ROM, look at `artifacts/new_game.png`. It should show the player in the bedroom. RAM assertions can pass on a wrong screen.
4. For a change in game behaviour, drive the game through that behaviour with `Emulator` and check both `read_state` and a `screenshot()`. Add it as a test using the `red` fixture.

Report which of these ran. "Tests pass" with ROM tests skipped means "passes without the game".

The other tests use a tiny synthetic cartridge from `tests/conftest.py`. They cover the wrapper, tools and memory parsing, not menu timing, text or movement.
