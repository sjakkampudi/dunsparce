# Dunsparce

## Setup

Install [uv](https://docs.astral.sh/uv/), then:

```sh
uv run bootstrap
```

This installs the dependencies, looks for your Pokémon Red ROM in the usual folders
(Downloads, Desktop, Documents, Games, ROMs), checks its SHA-1, copies it to `roms/`,
and runs the tests. If the ROM is somewhere else:

```sh
uv run bootstrap --rom path/to/red.gb
```

ROMs are not included and are never downloaded: dump one from your own cartridge.
Only the USA/Europe version is supported. `roms/` is gitignored.

## Play

```sh
uv run play
```

Arrow keys, `A` = A, `S` = B, `Return` = Start, `Backspace` = Select.
`Z` saves an emulator state and `X` loads it.

## Code

| Module | Contents |
| --- | --- |
| `emulator.py` | Headless PyBoy wrapper for any game: input, snapshots, screenshots |
| `pokemon_red.py` | Pokémon Red's memory map, `read_state` and the shiny check |
| `tools.py` | [Pydantic AI](https://ai.pydantic.dev) toolsets built on the two above |
| `cli.py` | `bootstrap` and `play` |

`pydantic-ai-slim` comes without model providers. To run an agent, add yours,
for example `uv add "pydantic-ai-slim[anthropic]"`.
