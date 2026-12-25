# Starter hunt

Finds a starter whose DVs would make it shiny in Generation 2, by trying different waits at the nickname prompt.

## Sub-features

- `route` plays from power-on to the prompt for each of the three starters.
- `search` tries waits in order, in parallel.
- `replay` reproduces one wait from power-on.

## How to get to it (user POV)

- `uv run hunt charmander` (or `squirtle`, `bulbasaur`), and `--wait N` to replay.

## Driving it with `uv run hunt`

Preconditions: the ROM is installed.

- **Replay.** Run `uv run hunt charmander --wait 18524`. It prints `DVs 6AAA, SHINY`.
- **Routes.** Run it with `--wait 0` for each starter. Open the PNG it saves: one ball is missing from the table.
- **Search.** Only when `starter.py` or `hunt.py` changed: `uv run hunt charmander`. Takes minutes.

## Gotchas

- If `test_known_shiny_replays_from_power_on` fails, input timing or emulation changed. If that was intended, search again and update the wait in the test, the README and here. Do not just delete the test.
- Red never shows a shiny. The proof is the DVs, which the `stats` check in [memory.md](memory.md) ties to the stats screen.
