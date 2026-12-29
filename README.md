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

## Let a model play

```sh
export ANTHROPIC_API_KEY=...   # or put it in .env and use: uv run --env-file .env agent
uv run agent
```

Or use your own Claude subscription, with no key. Sign in once with `claude auth login`, then:

```sh
uv run --with "pydantic-ai-slim[claude-agent]" agent --model claude-agent:claude-haiku-5-5
```

This counts toward your plan's limits. `--max-cost` has no effect there, because calls have
no price; `--max-steps` still works.

The model starts in the bedroom and has to reach Oak's lab. It sees a small
text map of the squares around it, plus any text on screen, built from the game's memory:

```
Pallet Town, x=12 y=6, facing up
..........
....####..
....####..
..S##D##..
....@.....
..........
..######..
..######..
..######..
```

`--view screen` gives it screenshots only, as a person would see the game. The run ends when the game's
memory says the player is in the lab, whatever the model claims, or when it hits
`--max-steps` (100 model calls) or `--max-cost` ($1). The cost cap is checked between
calls, so the last one can go slightly over, and it cannot work for a model Pydantic AI
has no price for.

Two switches change how the model behaves, and are off by default so that runs can be
compared: `--explore` encourages curiosity and points out repeated text and unused doors,
and `--nudges 3` asks it to go on, up to 3 times, when it stops playing.

Text runs also save a journal of the doors seen and the text read, with or without
`--explore`. The viewer shows it as it stood at each turn.

Each run saves the conversation and a GIF to `artifacts/agent/`. To look through your runs,
old ones included, turn by turn in a browser:

```sh
uv run runs
```

The default model is
`anthropic:claude-haiku-5-5`, which is cheap enough for testing; use `--model provider:name` for another. Providers other
than Anthropic need their extra, for example `uv add "pydantic-ai-slim[openai]"`.

## Play

```sh
uv run play
uv run play --state artifacts/charmander_18524.state
```

Arrow keys, `A` = A, `S` = B, `Return` = Start, `Backspace` = Select.
`Z` saves an emulator state and `X` loads it.

## Check the memory reads

```sh
uv run evidence
```

What the code knows about the game comes from fixed memory addresses, and a wrong one
gives a believable wrong number. This plays from power-on to the first rival battle and
compares each read with the screen: how the pixels scrolled, which sprites were drawn, and
the numbers in the menus. It saves screenshots with memory's claims drawn on top, and a GIF,
to `artifacts/evidence/`. Look at them: some things only an eye can judge.

All reads live in `red_memory.py`. A test fails if an address there has no evidence in
`.claude/skills/verify-dunsparce/features/memory.md`.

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
| `red_memory.py` | Every direct read of Pokémon Red's memory |
| `pokemon_red.py` | ROM check, `read_state` and the shiny check |
| `evidence.py` | Compares memory reads with the screen |
| `red_view.py` | Describes the screen as text: a map of the squares in view, or the dialogue |
| `red_text.py` | Plays text and scripted scenes through to the next decision |
| `journal.py` | Remembers text heard and doors seen, to point out repeats |
| `tools.py` | [Pydantic AI](https://ai.pydantic.dev) toolsets built on the two above |
| `starter.py` | Scripted route from power-on to a starter's nickname prompt |
| `hunt.py` | Parallel search over wait times, and replay |
| `agent.py` | Runs a model with the tools until it reaches the lab, and records it |
| `viewer.py` | Builds the web pages for looking back at runs, from the templates in `web/` |
| `cli.py` | `bootstrap`, `hunt`, `agent`, `runs`, `evidence` and `play` |
