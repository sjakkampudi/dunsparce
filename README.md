# dunsparce

A composable harness for autonomous gameplay: a runner steps an agent against an emulated
game, enforces step, time and spend limits, and records everything that happened so a run
can be watched, replayed and compared. Pokémon Red on PyBoy is the first game; the core
knows nothing about Pokémon, PyBoy or any model provider.

Design: [`docs/DESIGN.md`](docs/DESIGN.md). Milestones and status:
[`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md).

## Install

Needs [uv](https://docs.astral.sh/uv/) and Python 3.12 or later (uv fetches it if needed).

```sh
git clone <this repository> dunsparce && cd dunsparce
uv sync
uv run dunsparce --help
uv run pytest                 # no ROM, no network, no key, no cost
```

## A first run, with nothing to install

The fake emulator and counter game need no ROM:

```sh
uv run dunsparce run experiments/fake_random.toml
uv run dunsparce run experiments/fake_llm_stub.toml     # the LLM agent with a scripted stub model
```

Each run writes `runs/<id>/`: `run.json` (configuration, versions, hashes, assistance,
outcome), `events.jsonl` (one line per step), `frames/`, `observations/`, `start.state`,
`checkpoints/` and `agent/`.

## Pokémon Red

### ROM

Supply your own ROM of Pokémon Red (USA, Europe), SHA-1
`ea9bcae617fdf159b045185467ae58b2e4a48b9a`. No other revision is accepted. Put it at
`roms/pokemon_red.gb`, or point `DUNSPARCE_ROM` at it. `roms/`, `states/`, `runs/`, ROMs,
saves and `.env` are gitignored; never commit them.

```sh
sha1sum roms/pokemon_red.gb
```

### Start state

Experiments start in the bedroom, on the first controllable frame of a new game, with text
speed FAST and battle animations OFF. Build it once, by a scripted route from power-on; the
same ROM and PyBoy version always give the same bytes (rebuild it after updating dunsparce):

```sh
uv run dunsparce state build pokemon_red/bedroom
```

### Scripted, random and stub runs (no key)

```sh
uv run dunsparce check experiments/red_exit_house_scripted.toml
uv run dunsparce run experiments/red_exit_house_scripted.toml           # walks out: success
uv run dunsparce run experiments/red_exit_house_scripted.toml --window  # watch it in a window
uv run dunsparce run experiments/red_exit_house_random.toml --set limits.steps=30
uv run dunsparce run experiments/red_exit_house_llm_stub.toml           # full LLM path, no cost
uv run pytest -m rom -v                                                 # real-ROM tests
```

### A live run (needs a key, costs money)

The LLM agent calls Claude through Pydantic AI, which reads `ANTHROPIC_API_KEY`. Create a
key in the [Claude Console](https://platform.claude.com/), put it in a `.env` file in the
repository root (gitignored), and pass the file to `uv run`:

```sh
echo 'ANTHROPIC_API_KEY=sk-ant-...' > .env

DUNSPARCE_LIVE=1 uv run --env-file .env pytest -m live -v     # five decisions, $0.05 cap
uv run --env-file .env dunsparce run experiments/red_exit_house_haiku.toml \
    --set limits.steps=30 --set limits.spend_usd=0.50 --window
```

`dunsparce check` needs no key; `run` refuses to start without one (exit 2). A spend limit
stops the run once reported cost reaches it, so the last decision can overshoot by one. A
model with no known price stops a run that has a spend limit (`cost_unknown`) rather than
counting its cost as zero.

**Measured cost per decision:** _not yet measured. After the first live run, fill in the
tokens and cost per decision from `run.json` here (`totals` divided by `totals.steps`), and
correct the estimate in design §3 item 2._

| Model | Steps | Input tokens / decision | Output tokens / decision | Cost / decision |
| --- | --- | --- | --- | --- |
| `anthropic:claude-haiku-5-5` | | | | |

## Watching and comparing runs

```sh
uv run dunsparce runs                          # one line per run
uv run dunsparce view runs/<id>                # self-contained view.html: frames, thoughts, actions, cost
uv run dunsparce replay runs/<id>              # re-execute and verify every state hash ("verified N steps")
uv run dunsparce replay runs/<id> --window     # play it smoothly in a window
uv run dunsparce replay runs/<id> --video run.gif
uv run dunsparce replay runs/<id> --to-step 12 --save-state states/pokemon_red/stuck.state
uv run dunsparce runs --diff runs/<a> runs/<b> # configuration and assistance that differ
```

`view` needs only the run directory, so `view.html` can be sent to someone without the ROM.
`replay` reproduces the game, not the model: it reads actions and thoughts back from the
trace. A replay that does not reproduce its recorded state hashes exits 3 and names the
first step that differs (a different ROM, PyBoy version or adapter timing, or an edited
trace). If `view` cannot open a browser (for example under WSL), open the `view.html` path
it prints.

## Trying configurations

```sh
uv run dunsparce run <experiment> --set limits.steps=20 --set agent.image_turns=2
uv run dunsparce run <experiment> --label baseline
uv run dunsparce run <experiment> --trials 3        # seeds seed..seed+2, one group id
uv run dunsparce run --from runs/<id>              # the exact configuration of an earlier run
uv run dunsparce resume runs/<id>                  # continue a stopped run from its checkpoint
```

`--from` refuses if the ROM, the start state or a resource has changed since that run.
Exit codes: 0 for any orderly stop (success or a limit), 2 for configuration errors, 1 for
crashes, 3 for a replay that does not verify.

## Pursuing the Brock milestone

The research goal is an agent that wins the Boulder Badge from Brock with no human input.
The scenario `pokemon_red/brock` starts in the bedroom and records these milestones as they
are first reached: `starter`, `viridian_city`, `got_parcel`, `delivered_parcel`,
`viridian_forest`, `pewter_city`, `boulder_badge` (success). They are read from the game's
memory by the evaluator; the agent sees only the screen.

```sh
uv run dunsparce check experiments/red_brock_haiku.toml       # 3000 steps, 6 hours, $10 cap
uv run --env-file .env dunsparce run experiments/red_brock_haiku.toml
```

A long run can be stopped with Ctrl-C at any time; the step under way finishes, and a
checkpoint is written. Continue it, optionally with new limits:

```sh
uv run --env-file .env dunsparce resume runs/<id>
uv run --env-file .env dunsparce resume runs/<id> --set limits.spend_usd=20
```

A run that stopped on a limit (steps, time, spend) can be resumed the same way. Each resume
is recorded in `run.json` under `interventions`, with whether the agent's own state was
restored; a run resumed without it is no longer comparable with uninterrupted ones.
`replay` and `view` treat a resumed run as one run.

When an attempt gets stuck, `view` shows where, and
`replay runs/<id> --to-step N --save-state states/pokemon_red/<name>.state` turns that
moment into a start state for trying the next configuration.

## What CI covers

GitHub Actions runs `uv run ruff check`, `uv run ruff format --check` and `uv run pytest`
on every push. That covers the core (every stop reason, limits, configuration errors,
traces), the fake emulator and game, the PyBoy adapter on a homebrew cartridge built in
the tests, replay, view and runs on fake runs, and the LLM agent driven by Pydantic AI's
function and test models.

CI does **not** run the real-ROM tests (`-m rom`, which need your ROM), the live test
(`-m live`, which needs a key and costs money), or any window. Run those locally.
