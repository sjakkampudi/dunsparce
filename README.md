# Dunsparce

## Setup

Install [uv](https://docs.astral.sh/uv/), then:

```sh
uv run bootstrap
```

This installs the dependencies and the pre-commit hook, looks for your Pokémon Red ROM in the usual folders
(Downloads, Desktop, Documents, Games, ROMs), checks its SHA-1, copies it to `roms/`,
and runs the tests. If the ROM is somewhere else:

```sh
uv run bootstrap --rom path/to/red.gb
```

ROMs are not included and are never downloaded: dump one from your own cartridge.
Only the USA/Europe version is supported. `roms/` is gitignored.

## Hunt for a shiny starter

```sh
uv run hunt charmander               # or squirtle, bulbasaur
uv run hunt charmander --wait 18524  # replay a known hit
```

Red has no visible shinies. Here "shiny" means the starter's DVs would make it shiny
once traded to Generation 2, about 1 in 8,192.

The game rolls DVs just after you answer the nickname prompt. The hunt plays a scripted
route to that prompt, saves, then tries waiting 0, 1, 2... frames before answering. The
same ROM, code and PyBoy version always give the same result, so a hit is shared as
one number:

| Starter | Wait | DVs |
| --- | --- | --- |
| charmander | 18524 | `6AAA` |

Hits are replayed from power-on before being reported, then saved to `artifacts/`.
Changing the timing of the route in `starter.py` or upgrading PyBoy can change every wait.

## Play

```sh
uv run play
uv run play --state artifacts/charmander_18524.state
```

Arrow keys, `A` = A, `S` = B, `Return` = Start, `Backspace` = Select.
`Z` saves an emulator state and `X` loads it.

## Lint and CI

[Ruff](https://docs.astral.sh/ruff/) lints staged files with its default rules and formats
them before each commit. If it changes a file, stage it and commit again. To check
everything: `uv run ruff check` and `uv run ruff format --check`.

GitHub Actions runs both, plus the tests, on every push and pull request. It has no ROM,
so the tests that need the real game are skipped there: run `uv run pytest` locally with
your ROM before merging.

## Code

| Module | Contents |
| --- | --- |
| `emulator.py` | Headless PyBoy wrapper for any game: input, snapshots, screenshots |
| `pokemon_red.py` | Pokémon Red's memory map, `read_state` and the shiny check |
| `tools.py` | [Pydantic AI](https://ai.pydantic.dev) toolsets built on the two above |
| `starter.py` | Scripted route from power-on to a starter's nickname prompt |
| `hunt.py` | Parallel search over wait times, and replay |
| `cli.py` | `bootstrap`, `hunt` and `play` |

`pydantic-ai-slim` comes without model providers. To run an agent, add yours,
for example `uv add "pydantic-ai-slim[anthropic]"`.
