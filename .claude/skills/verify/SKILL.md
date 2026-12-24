---
name: verify
description: Verify a change to dunsparce works. Use after editing emulator, game, tool or bootstrap code, and before committing or claiming something works.
---

# Verify

1. Run `uv run ruff check`, `uv run ruff format` and `uv run pytest`. Fix lint findings in the code; do not add `noqa` or ignore rules without asking.
2. Read the skip summary. If the ROM tests were skipped, nothing has been checked against Pokémon Red. Run `uv run bootstrap`; if it finds no ROM, ask the developer for theirs (`--rom path`). Never download one.
3. With the ROM, look at `artifacts/new_game.png`. It should show the player in the bedroom. RAM assertions can pass on a wrong screen.
4. If `test_known_shiny_replays_from_power_on` fails, input timing or emulation changed. If that was intended, rerun `uv run hunt charmander` (minutes) and update the wait in the test and the README. Do not just delete it.
5. For a change in game behaviour, drive the game through that behaviour with `Emulator` and check both `read_state` and a `screenshot()`. Add it as a test using the `red` fixture.

A green GitHub Actions run does not cover the game: it has no ROM.

Report which of these ran. "Tests pass" with ROM tests skipped means "passes without the game".

The other tests use a tiny synthetic cartridge from `tests/conftest.py`. They cover the wrapper, tools and memory parsing, not menu timing, text or movement.
