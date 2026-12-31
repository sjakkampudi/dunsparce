# Dunsparce — technical design

Status: proposed, for collaborator review. Nothing here is implemented yet.
Read with `PROJECT_BRIEF.md` (vision) and `MVP_CONTEXT.md` (first-slice scope).

## 1. Summary

Dunsparce is a small Python harness in which a **runner** steps an **agent** against an
**environment** and writes down everything that happened. The environment is composed from an
emulator adapter, a game adapter, observation adapters and an action adapter. The agent is
anything that maps an observation to an action.

Five decisions shape the rest of the document:

| # | Decision | Why |
| --- | --- | --- |
| D1 | The runner owns the observe–act loop: `agent.act(observation) -> decision`. | One contract for scripted, learned and LLM agents; limits, tracing and checkpoints live in one place. |
| D2 | Model independence sits at the `Agent` boundary. The core has no model, message or tool-call concept. | An RL policy or JEV must not have to pretend to be a chat model. |
| D3 | The one API-backed agent uses Pydantic AI as a *model client only*, with Claude first. | Provider swap (including OpenAI-compatible local servers) becomes a config string; its fake models make tests free. |
| D4 | Default observation is the screenshot. Structured, memory-derived views are optional, labelled *privileged*, and recorded. | Clean research baseline; assistance stays an explicit variable. |
| D5 | Clean slate. The prototype on `origin/test-bootstrap` is reference reading, not a base. | Decided by Srikanth. Consequences in §12. |

## 2. Repository state (28 Dec 2026)

- `playground/srikanths-mvp` equals `main`: a one-line `README.md`. `docs/` and `roms/` are
  untracked.
- **There is no `.gitignore` on this branch**, and `roms/` holds a Pokémon Red ROM and a
  `.ram` save. The first commit of implementation must add ignore rules for `roms/`,
  `*.gb`, `*.gbc`, `*.ram`, `*.state`, `states/`, `runs/` and `.env` before anything else
  is staged.
- The ROM's SHA-1 is `ea9bcae617fdf159b045185467ae58b2e4a48b9a`, the USA/Europe revision
  that the pret/pokered disassembly documents. This is the only supported ROM for the MVP.
- `.venv` is left over from the prototype: Python 3.12 via uv, PyBoy 2.9.1,
  pydantic-ai-slim 2.84, Pillow, pytest, ruff, pre-commit. It contains an editable install
  pointing at a `src/` that does not exist here. `uv sync` against a new `pyproject.toml`
  replaces it.
- `origin/test-bootstrap` holds a working single-purpose prototype (shiny hunt, a text map
  view, a Pydantic AI tool-loop agent that walks to Oak's lab). Its loop is owned by the
  LLM framework and its agent imports Pokémon code directly, which is the opposite of D1
  and D2.
- No inference credentials are set in the development shell.

Conventions kept because the toolchain is already installed and they cost nothing: uv,
`src/` layout, Python ≥ 3.12, ruff defaults, pytest, a pre-commit hook, GitHub Actions.

## 3. Assumptions challenged

1. **"Nine building blocks" does not mean nine interfaces.** The MVP needs four protocols
   (`Emulator`, `Game`, `Agent`, `EventSink`) and three small concrete classes
   (`Environment`, observation adapter, action adapter). Model integration is not a core
   interface at all (D2). Memory is not a core interface in the MVP (§8.3).
2. **Screenshots are not the cost problem; history is.** A 160×144 frame scaled 3× is
   480×432, on the order of 300 input tokens for Claude (rough rule: width × height / 750;
   to be confirmed from measured usage on the first live run). A request that carries 20
   past turns costs far more than the one new image. So the cost controls that matter are
   a bounded context, few images kept in it, a cache-friendly prompt prefix, and several
   button presses per decision (§8.2). "One screenshot, then a planned run of actions" is
   exactly what a bounded action sequence gives, so it is in the MVP rather than deferred.
3. **Long action sequences run blind.** If a wild battle starts on press 3 of 10, presses
   4–10 land in the battle menu. The MVP caps sequence length in config and accepts this.
   The later fix is a game-provided interrupt (stop the sequence when the context
   changes), which uses privileged state and must therefore be recorded as assistance.
4. **"Fresh game" should not mean power-on by default.** The title screen, Oak's speech
   and name entry are many decisions of low research value and high variance. Proposed
   standard start: a save state taken on the first controllable frame in the bedroom.
   It is built by a scripted route (§5.6). Power-on remains a valid scenario start. Either
   way the start is recorded.
5. **The goal text is assistance.** "Get the Boulder Badge from Brock in Pewter City" tells
   the agent more than "play the game". Goal text is part of the scenario and of the
   recorded assistance.
6. **Giving the agent save/load-state actions is save-scumming.** It is a legitimate
   experiment, but not a default. Off unless configured; flagged in the run manifest.
7. **Evaluator signals can leak.** Milestone events go to the trace and console, never
   into observations, unless an experiment turns on "progress feedback" as assistance.
8. **One run proves nothing about a model.** Model calls are stochastic. The harness
   records what makes runs comparable (start state hash, config, seed, resource hashes);
   comparison needs repeated trials, which is an analysis concern after the MVP.
9. **Candidates not adopted:** Gymnasium (we borrow `reset`/`step`; its space types and
   reward-centric API buy nothing yet), LiteLLM (D3 covers the need), SQLite (append-only
   JSONL is enough until we query across many runs), a plugin system (a dict of names is
   enough).
10. **One universal observation or action schema would be wrong.** Observations are named
    parts; actions are named with JSON-schema arguments. Agents declare what they accept
    and assembly checks it (§7).

## 4. Architecture

```
            experiment.toml
                  │
              assemble()  ── compatibility checks, resource selection, manifest
                  │
   ┌──────────────▼───────────────────────────────────────────────┐
   │ Runner: loop, limits, checkpoints, events                    │
   │                                                              │
   │   observation ──────────►  Agent.act()  ──────► decision     │
   │        ▲                   (owns model, context, memory)  │  │
   │        │                                                  ▼  │
   │   Environment.step(action)  ◄─────────────────────────────┘  │
   │     ├ ActionAdapter   validate, translate to inputs          │
   │     ├ Emulator        frames, inputs, screen, memory, state  │
   │     ├ ObservationAdapters   build agent-visible parts        │
   │     └ Game            ROM identity, privileged state         │
   │                                                              │
   │   Evaluator(Game, Emulator) ──► progress   (never to agent)  │
   │   EventSinks ──► run directory (JSONL, frames, checkpoints)  │
   └──────────────────────────────────────────────────────────────┘
```

Structural rules:

- The agent never receives the `Emulator` or `Game` object. It receives observations, an
  action specification, a goal and a resource catalog. That is what keeps evaluator-only
  state out of reach.
- The emulator advances only inside `Environment.step`. It is paused during inference by
  construction, not by a timer.
- Whatever changes the game goes through the runner. Whatever changes only the agent's
  mind (reading a resource, updating notes, extra model calls) is the agent's business,
  but what it was *given* is selected and recorded by the runner.

### 4.1 Package layout

```
src/dunsparce/
  core/
    types.py        Observation, Part, Action, ActionSpec, Decision, Usage, Progress, StopReason
    protocols.py    Emulator, Game, Agent, ObservationAdapter, ActionAdapter, Evaluator, EventSink
    environment.py  Environment (composition of the adapters)
    runner.py       the loop
    limits.py       budget accounting and stop reasons
    trace.py        run directory, JSONL sink, manifest
    resources.py    Markdown resource discovery and catalog
    config.py       experiment schema, assemble(), compatibility checks
    registry.py     {"pyboy": "dunsparce.emulators.pyboy:PyBoyEmulator", ...}
  emulators/pyboy.py
  games/pokemon_red/   game.py, memory.py, scenarios.py, resources/*.md
  actions/controller.py
  observations/screen.py
  agents/            random.py, scripted.py, llm.py
  testing/           fake emulator, fake game, emulator contract tests
  cli.py
```

`core/` imports nothing from `pyboy`, `pydantic_ai`, or any `games/`, `emulators/`,
`agents/` module. A test parses the imports and fails if that changes. This one test is
the cheapest enforcement of "game-agnostic core".

## 5. Interfaces

Sketches, not final signatures. Types are frozen dataclasses; protocols are
`typing.Protocol`. Everything is synchronous (§11, T4).

### 5.1 Observation and action

```python
Visibility = Literal["human", "privileged"]     # could a person holding the console see it?

@dataclass(frozen=True)
class Part:
    kind: Literal["image", "text", "json", "array"]
    data: Any                                    # PNG bytes, str, dict, ndarray
    visibility: Visibility
    source: str                                  # adapter id, e.g. "screen"

@dataclass(frozen=True)
class Observation:
    step: int
    frame: int                                   # emulated frames since scenario start
    parts: Mapping[str, Part]                    # {"screen": Part(...)}
    last_action_error: str | None = None         # why the previous action was rejected

@dataclass(frozen=True)
class ActionSpec:
    name: str                                    # "press_buttons"
    description: str
    parameters: dict                             # JSON Schema
    level: Literal["raw", "sequence", "macro"]   # recorded as assistance

@dataclass(frozen=True)
class Action:
    name: str
    args: Mapping[str, Any]
```

JSON Schema is not an LLM-ism: it is a compact way to say "a list of at most 10 buttons".
An LLM agent turns specs into tool definitions; a random agent samples from the schema; a
learned policy can use a fixed discrete mapping declared by its own adapter.

### 5.2 Emulator

```python
class Emulator(Protocol):
    name: str; version: str
    platform: str                                # "gb"
    buttons: tuple[str, ...]
    capabilities: frozenset[str]                 # {"screen", "memory", "save_state"}

    def load(self, rom: bytes) -> None
    def run(self, frames: int, held: Collection[str] = ()) -> None
    def screen(self) -> Image                    # current frame, no side effects
    def read(self, address: int, length: int = 1) -> bytes
    def save_state(self) -> bytes
    def load_state(self, state: bytes) -> None
    def close(self) -> None
```

`run(frames, held)` is the only way time passes. A "press" is `run(hold, {b})` then
`run(settle)`. This is the smallest primitive that PyBoy, mGBA and a fake can all provide.

Required properties, checked by a shared contract test suite (§9): determinism (same
state and inputs give the same state hash), state round-trip, `screen()` and `read()` do
not change what happens next, and the adapter never reads or writes save files beside the
ROM.

### 5.3 Game

```python
class Game(Protocol):
    id: str                                      # "pokemon_red"
    platform: str                                # must match the emulator's
    def identify(self, rom: bytes) -> RomInfo    # raises on unknown hash
    def state(self, emu: MemoryReader) -> dict   # privileged, game-specific keys
    def scenarios(self) -> Mapping[str, Scenario]
    resources_path: Path | None
    rom_required: bool                           # False only for fakes that need no ROM file
```

`Game.state` returns a plain dict with game-specific keys (`map_id`, `x`, `y`, `badges`,
`party_count`, …). The core never interprets it. Predicates over it are supplied by the
game. Every memory address lives in one module (`games/pokemon_red/memory.py`), cites its
pret/pokered symbol, and has a real-ROM test, because a wrong address returns a plausible
wrong number rather than an error.

### 5.4 Environment and adapters

```python
class ObservationAdapter(Protocol):
    id: str
    requires: frozenset[str]                     # emulator capabilities, optionally "game:<id>"
    def observe(self, emu: Emulator, game: Game) -> Mapping[str, Part]

class ActionAdapter(Protocol):
    def specs(self) -> Sequence[ActionSpec]
    def validate(self, action: Action) -> str | None      # error text, or None
    def execute(self, action: Action, emu: Emulator) -> int   # frames advanced

class Environment:                               # concrete, in core
    def reset(self, rom: bytes, start_state: bytes | None) -> Observation
    def step(self, action: Action) -> StepResult  # observation, frames, error
    def snapshot(self) -> bytes; def restore(self, state: bytes) -> None
```

MVP adapters:

- `screen`: PNG of the frame, nearest-neighbour upscaled by `scale` (default 3),
  visibility `human`.
- `controller`: `press_buttons(buttons: list, 1..max_sequence)` and
  `wait(frames: 1..600)`. Each press holds 8 frames and settles to 24 in total; both
  numbers are adapter config and are recorded. One overworld press is one tile or one
  turn, and that fact belongs in a controls resource, not in code.

An invalid action advances no frames, is returned to the agent in
`last_action_error`, counts as a step, and counts toward a consecutive-invalid limit.

### 5.5 Agent

```python
@dataclass(frozen=True)
class AgentContext:
    goal: str
    actions: Sequence[ActionSpec]
    observation_parts: Mapping[str, PartSpec]    # name -> kind, visibility
    resources: ResourceCatalog
    seed: int
    workdir: Path                                # runs/<id>/agent/, agent-owned

@dataclass(frozen=True)
class Decision:
    action: Action
    thought: str | None = None                   # why, in the agent's words; shown in the viewer
    usage: Usage | None = None
    info: Mapping[str, Any] = {}                 # traced verbatim: resources read, notes diff

@dataclass(frozen=True)
class Usage:
    requests: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    cost_usd: Decimal | None = None              # None means unknown, never zero
    latency_s: float = 0.0

class Agent(Protocol):
    accepts: frozenset[str]                      # part kinds: {"image", "text"}
    reports_cost: bool
    identity: Mapping[str, str]                  # for the manifest: type, model, provider
    def setup(self, ctx: AgentContext) -> None
    def act(self, obs: Observation) -> Decision
    def save(self) -> bytes | None               # None: cannot be resumed with its state
    def load(self, state: bytes) -> None
    def close(self) -> None
```

Owned by the agent: prompts, message format, context window, working memory, retries of
its own inference, how it consumes resources. Owned by the runner: when the agent is
asked, what it is allowed to see and do, all limits, all persistence, the verdict.

`thought` is a first-class field, not a key buried in `info`, because watching a run next
to the agent's reasoning is a primary use of the harness (§9.1). It is optional: a random
agent has none, a learned policy might put action probabilities in `info` instead. The
runner stores it and never interprets it.

An agent that cannot produce an action raises `AgentError`; the runner checkpoints and
ends the run with `agent_error`. The runner never substitutes an action of its own.

### 5.6 Scenario and evaluation

```python
@dataclass(frozen=True)
class Scenario:
    id: str                                      # "pokemon_red/exit_house"
    game: str
    start: PowerOn | StateFile                   # StateFile(path, sha256)
    goal: str                                    # agent-visible
    milestones: Sequence[Milestone]              # ordered, name + predicate over Game.state
    success: str                                 # name of the milestone that ends the run
    default_limits: Limits
```

After every step the runner calls the evaluator, which reads `Game.state` and returns
`Progress(milestones_reached, metrics, success)`. The agent's own claims are ignored. A
milestone is recorded once, with the step and frame at which it first held.

Scenarios for Pokémon Red:

| Scenario | Start | Success | Purpose |
| --- | --- | --- | --- |
| `exit_house` | bedroom state | current map is Pallet Town | Smoke test: tens of decisions, cents. |
| `brock` | bedroom state | Boulder Badge bit set | Research milestone, built after the MVP. Ordered milestones: starter obtained, Viridian City, parcel delivered, Viridian Forest, Pewter City, badge. |

Save states are derived from the ROM, so they are gitignored. Each lives in `states/`
with a sidecar JSON: ROM SHA-1, emulator name and version, how it was made, description.
Loading a state whose sidecar does not match the running ROM or emulator version is an
assembly error. The standard bedroom state is produced by `dunsparce state build
pokemon_red/bedroom`, a scripted input route from power-on, so anyone with the ROM
regenerates the same bytes. `replay --save-state` cuts further states out of earlier runs
(§9.1). `dunsparce play` (an SDL window with a save hotkey) is an optional convenience
for making states by hand.

## 6. The loop, limits and stop reasons

```
obs = env.reset(scenario); agent.setup(ctx); emit(run_started)
while True:
    if limits.exceeded(): stop(reason)
    decision = agent.act(obs)                    # AgentError -> stop(agent_error)
    limits.add(decision.usage)
    result = env.step(decision.action)
    progress = evaluator.check()
    emit(step, ...); maybe_checkpoint()
    if progress.success: stop(success)
    obs = result.observation
```

| Limit | Unit | Notes |
| --- | --- | --- |
| `steps` | decisions | Always required. |
| `frames` | emulated frames | Game time; makes agents with different sequence lengths comparable. |
| `wall_seconds` | real time | Checked between steps; per-request timeout is the agent's. |
| `spend_usd` | reported cost | Checked after each decision, so the last one can overshoot by one decision. |
| `consecutive_invalid` | decisions | Default 5. |

Unknown cost: if `spend_usd` is set and the agent declares `reports_cost = False`,
assembly fails. If a decision arrives with `cost_usd = None` while a spend limit is
active, the run stops with `cost_unknown`. `allow_unknown_cost = true` is the explicit
opt-out and is recorded.

Stop reasons: `success`, `step_limit`, `frame_limit`, `time_limit`, `spend_limit`,
`cost_unknown`, `invalid_actions`, `agent_error`, `emulator_error`, `interrupted`. Ctrl-C
writes a checkpoint and ends with `interrupted`. The CLI exits 0 for any orderly stop, 2
for configuration errors, 1 for crashes.

Repetition is measured, not acted on, in the MVP: the runner hashes the screen after each
step and records the length of unchanged streaks.

## 7. Assembly, capabilities and configuration

```toml
# experiments/red_exit_house_haiku.toml
scenario = "pokemon_red/exit_house"
seed = 0

[rom]
path = "roms/pokemon_red.gb"          # or DUNSPARCE_ROM

[emulator]
type = "pyboy"

[observation]
parts = ["screen"]
screen = { scale = 3 }

[actions]
type = "controller"
max_sequence = 10

[agent]
type = "llm"
model = "anthropic:claude-haiku-5-5"
history_turns = 20
image_turns = 3

[resources]
pinned  = ["pokemon_red/controls"]
catalog = ["gen1/*"]

[limits]
steps = 200
wall_seconds = 1800
spend_usd = 2.00

[trace]
checkpoint_every = 50
```

- Format: TOML through the standard library, validated into Pydantic models so that a
  missing or misspelt key produces a precise message.
- `type` is looked up in a dict in `registry.py`. A dotted path (`"pkg.mod:Class"`) is
  also accepted, which is the whole out-of-tree extension story for now.
- `assemble()` builds everything and reports *all* incompatibilities at once:
  game platform vs emulator platform; scenario game vs configured game; ROM hash vs
  `Game.identify`; state sidecar vs ROM and emulator; each observation adapter's
  `requires` vs emulator capabilities; configured part kinds vs `agent.accepts`; spend
  limit vs `reports_cost`.
- Capabilities are plain strings in frozensets. No capability classes, no negotiation.
- `dunsparce check <file>` runs assembly without running the experiment.

CLI: `run`, `check`, `state build`, `runs`, `view`, `replay`, optionally `play`, later
`resume`.

Trying configurations is the everyday workflow, so it gets a few small affordances:

- `--set limits.steps=20` overrides any key without editing the file. The resolved
  configuration is what gets recorded.
- `--label <text>` names a run; `--trials N` runs the same configuration N times with
  seeds `seed … seed+N-1`, as separate run directories sharing a `group` id.
- `dunsparce run --from runs/<id>` re-runs the exact resolved configuration of an earlier
  run, and fails if the ROM, start state or a resource no longer matches its recorded hash.
- `dunsparce runs` prints one line per run directory from its `run.json`: label, scenario,
  agent and model, stop reason, last milestone, steps, cost. `dunsparce runs --diff A B`
  prints the configuration keys and assistance entries that differ between two runs.

- `dunsparce run <file> --window` shows the game while the agent plays (§9.1).

That is a directory scan, not a database. It is enough to answer "what did I change and
what happened" for tens of runs.

## 8. Resources, the LLM agent and memory

### 8.1 Resources

A resource is a Markdown file with front matter:

```markdown
---
id: gen1/type-chart
title: Generation I type matchups
summary: Which attack types are strong or weak against which.
kind: knowledge          # knowledge | skill | strategy | walkthrough
scope: generation:1      # generic | generation:N | game:<id> | component:<id>
version: 1
---
```

Components may each contribute a directory (game, action adapter, observation adapter).
The experiment names what is included: `pinned` resources are handed over in full,
`catalog` resources as id plus summary with the body available on request. The runner
resolves the selection into a `ResourceCatalog`, records each id, version and SHA-256 in
the manifest, and passes it to `Agent.setup`. How an agent consumes it is its own affair;
a non-LLM agent can ignore it or read a structured file listed the same way.

`scope` exists so that "do Generation I skills help in FireRed?" is a config change.
`kind` exists so that a walkthrough is never mistaken for neutral mechanics.

No retrieval system: a directory walk and a dict.

### 8.2 The LLM agent

`agents/llm.py` and its offline stub (`agents/llm_stub.py`) are the only modules that
import `pydantic_ai`. The agent uses the single-request
API (`pydantic_ai.direct.model_request_sync`) and builds its own message list. It does
not use Pydantic AI's `Agent` class or tool loop.

Per decision:

1. Build the request: system prompt (role, goal, pinned resources, catalog summaries),
   notes, the last `history_turns` turns, the new observation.
2. Offer two kinds of tools: the environment's `ActionSpec`s, and agent-internal ones
   (`read_resource(id)`, `update_notes(text)`).
3. If the model calls an internal tool, answer it and ask again, up to a small
   per-decision cap. If it calls an action tool, return that as the `Decision`.
4. If it produces no usable call, re-ask once with the error; then return the malformed
   action so that the runner's invalid-action accounting applies.

The system prompt asks for one or two sentences before each action: what the model sees
and what it is trying. That text becomes `Decision.thought`. If the provider returns
separate reasoning content (extended thinking, where enabled), it is stored alongside in
`info["reasoning"]`. Internal tool calls made during the decision are listed in `info`,
so the viewer can show "read gen1/type-chart, then pressed A". The full request and
response for every model call go to `agent/exchanges.jsonl`, keyed by step, for when the
summary is not enough. The stated thought costs a few dozen output tokens per decision
and can be turned off (`agent.explain = false`), at the price of an opaque run.

Usage across all requests in a decision is summed. Cost comes from the response's price
calculation; when the model has no known price the cost is `None`, which the limits treat
as unknown (§6). Transient API errors are retried with backoff a bounded number of times,
then raised as `AgentError`. The model name the provider reports is recorded next to the
one requested.

Cost controls, all in the MVP because they are cheap and decide whether a Brock attempt
fits in a $10–20 cap:

- Up to `max_sequence` presses per decision, so one screenshot per plan, not per press.
- Images kept only for the last `image_turns` turns; older ones become a text stub.
- History trimmed in blocks (grow to 2×, cut to 1×) rather than sliding by one, so the
  prompt prefix stays byte-stable between cuts and provider prompt caching applies.
- A `max_tokens` ceiling per request.

**Offline stub model.** `model = "stub"` selects a scripted model built on Pydantic AI's
function model: it returns a list of (thought, tool call) pairs given in the experiment
file, then repeats the last one. Everything else is the real agent: prompt building, tool
mapping, internal tools, history trimming, usage accounting, tracing. It reports token
counts and a configurable price, or no price, so cost limits can be exercised. It exists
so that a person, or a coding agent that cannot call a model, can run the whole LLM path
from the CLI, watch it in the window and the viewer, and spend nothing. It is recorded in
the manifest as what it is, so a stub run can never be mistaken for a model run.

Model independence in practice:

| Target | How it plugs in |
| --- | --- |
| Another hosted provider | `model = "provider:name"` plus that provider's extra. |
| Self-hosted, OpenAI-compatible server (vLLM, Ollama, llama.cpp) | Same agent, model string and base URL. Cost is unknown, so use step, frame and time limits and record latency. |
| In-process policy, learned or scripted | Implements `Agent` directly. May need an observation adapter that emits an `array` part. |
| JEV | Unknown contract. If it speaks a chat-style HTTP API it is the second row; if it has its own observation and action interface it is the third. Nothing in the core needs to change for either. |

If Pydantic AI stops fitting, one module is rewritten.

### 8.3 Memory

Static knowledge is resources (§8.1). Run-specific knowledge is owned by the agent in the
MVP: a bounded notes scratchpad the model edits through `update_notes`, always present in
the prompt, persisted in `runs/<id>/agent/` and in `Agent.save()`. Its type is recorded
as assistance.

A shared memory interface is deferred until a second agent needs the same store. Until
then an interface would be a guess.

## 9. Run artifacts

```
runs/20261228T151203Z-exit_house-llm-3f9a/
  run.json           manifest, rewritten at the end with the outcome
  events.jsonl       append-only, one object per line, flushed per step
  frames/000042.png  the screen after each step, always, whatever the agent was shown
  observations/      what the agent was shown, image parts stored once by content hash
  start.state        copy of the start state, so the run replays without the states/ folder
  checkpoints/000050.state, 000050.agent, 000050.json
  agent/             agent-owned: raw model exchanges, notes
```

`run.json` holds: schema version; resolved configuration; git commit and dirty flag;
package versions; ROM SHA-1; start state SHA-256; emulator name and version; agent
identity (type, requested and reported model, provider); selected resources with hashes;
seed; start and end times; stop reason; milestones with step and frame; totals for steps,
frames, wall time, requests, tokens, cost (or "unknown"), invalid actions, longest
unchanged-screen streak; operator interventions (resumes).

It also holds an **assistance block derived from the components**, not typed by hand:
each observation part with its visibility, action levels, resources by kind and scope,
goal text, memory type, save-state access, progress feedback.

Event types: `run_started`, `step` (observation references, action, `thought`,
`Decision.info`, usage, frames advanced, action error, screen hash, emulator-state hash), `milestone`, `checkpoint`, `error`,
`run_ended`. Sinks implement `EventSink.emit(event)`; the MVP has a JSONL sink and a
console sink. A dashboard or OpenTelemetry exporter later is another sink.

### 9.1 Watching a run

Two tools after the fact, because they answer different needs and fail differently, and
one option during the run.

**`dunsparce view <run>`** needs only the run directory: no ROM, no emulator, no model.
It writes one self-contained `view.html` next to the trace and opens it. The page steps
through the run: the screen after each step, beside it the agent's thought, the action
taken, any rejected action and its error, resources read, tokens and cost so far, and
milestones as they are reached. Arrow keys step, a slider scrubs, a play button advances
at a chosen rate, and milestones and errors are jump targets. It can be opened on a run
that is still going or that crashed, and it can be sent to a collaborator who has no ROM.
This is a generated static file, not the deferred web UI: no server, no framework, one
template.

The agent is shown exactly what the trace says it was shown. If its observation was text
or a downscaled image, the page shows that next to the true screen, so "what it saw" and
"what happened" are never confused.

**`dunsparce replay <run>`** needs the ROM (or, for a run on the fake components, nothing). It runs the same runner with a `ReplayAgent`
that reads actions from `events.jsonl` instead of deciding, from `start.state`, with no
model calls. It does two things `view` cannot:

- It verifies. The emulator-state hash after every step is compared with the recorded
  one; the first mismatch is reported with its step number. A mismatch means the ROM,
  emulator version or adapter timing changed, and the run is not reproducible as recorded.
- It shows motion. The stored frames are one per decision; a ten-press walk is a jump cut.
  Replay regenerates every emulated frame, so `--window` plays the run in an SDL window
  with the current thought and action printed in the terminal, and `--video out.gif`
  renders it with the thought as a caption (GIF through Pillow; MP4 would add an encoder
  dependency and is deferred). `--speed` sets the playback rate. Starting playback from a
  later checkpoint is deferred.

Replay also turns any step of any run into a starting point: `replay --to-step N
--save-state states/x.state` produces a scenario start from the moment an agent got
stuck, which is how failures become repeatable test scenarios for the next configuration.

Limits to be honest about: replay reproduces the *game*, not the *model*. Thoughts are
read back from the trace; nothing is re-inferred. Replaying across a PyBoy upgrade may
fail verification, which is why the emulator version is pinned and recorded. And a run is
only as watchable as its agent is talkative: a learned policy with no `thought` shows
actions and whatever it put in `info`.

**Live, during a run.** The console sink prints step, thought and action as they happen.
`dunsparce run <file> --window` (equivalently `emulator.window = true`) also opens the
emulator's own window and advances frames at real-time speed, so the game can be watched
as the agent plays; the picture holds still while the agent is deciding. This is an
option of the emulator adapter. The runner and core do not know about it. Headless at
full speed stays the default. The window must not change the game: the same actions give
the same state hashes with and without it, and a test checks that. It does change
wall-clock time, so `wall_seconds` limits are reached sooner in game terms; the setting is
recorded in `run.json` as a display option, not as assistance.

### 9.2 Checkpoints

Checkpoints are written from M1. `resume` (M7) restores the emulator, the
counters and, where `Agent.save()` returned something, the agent. An agent resumed
without its state is recorded as such, because that run is no longer comparable.

## 10. Testing strategy

| Layer | Needs | Runs in CI | What it covers |
| --- | --- | --- | --- |
| Core unit tests | nothing | yes | Loop, every stop reason, limit arithmetic, unknown cost, invalid actions, checkpoint writing, manifest and event schema, config and compatibility errors, Ctrl-C, the import-boundary rule. |
| Fake components | nothing | yes | `FakeEmulator` (deterministic byte machine with a synthetic screen) and `CounterGame` (press A *n* times to win). A full run with these is acceptance criterion 6: a second emulator and game with no core change. |
| Emulator contract suite | nothing | yes | One parametrised suite run against the fake and against PyBoy. PyBoy is driven with a tiny homebrew cartridge assembled in a fixture, so no commercial ROM is needed. |
| LLM agent tests | nothing | yes | Pydantic AI's function and test models script the responses: tool call to `Action`, internal tools, malformed output, retries, usage and cost summing, unpriced model, context trimming. |
| Viewer and replay | nothing | yes | A fake-component run is replayed and every state hash matches; a deliberately altered action makes replay report the right step; `view.html` is generated from a finished, an interrupted and an empty run and contains each step's thought and action. |
| Real-ROM tests | ROM with the right SHA-1 | no, skipped | Every memory read against a known state; scenario states load; a scripted agent completes `exit_house`; replay reproduces state hashes. Marker `rom`. |
| Live smoke test | key and `DUNSPARCE_LIVE=1` | never | Five decisions with a $0.05 cap against the real API. Marker `live`. |

`uv run pytest` with no ROM and no key must pass and must cost nothing. Reports state
which of the last two layers were actually executed.

**Checking by hand.** Automated tests cannot judge whether a run looks right, and the
coding agent that builds this cannot call a model or necessarily see a window. So every
milestone in `IMPLEMENTATION_PLAN.md` also has a short human check: commands to type and
what should be seen. Until the live milestone none of them needs a key; the stub model
(§8.2) stands in for the model. The live milestone is run by a person.

## 11. Tradeoffs

| | Chosen | Alternative | Cost of the choice |
| --- | --- | --- | --- |
| T1 | Runner-owned loop | LLM framework drives the emulator through tools | We write context management ourselves (about 150 lines) and forgo the framework's agent features. |
| T2 | Agent as the model boundary | A core `ModelClient` interface | Two LLM agents would each talk to Pydantic AI directly; extract a helper when that happens. |
| T3 | Named observation parts, named actions with JSON Schema | Typed universal state, Gymnasium spaces | Compatibility is checked by kind, not by deep structure; a mismatch inside a `json` part shows up at run time. |
| T4 | Synchronous protocols | Async throughout | No concurrent environments in one process. Parallel trials are separate processes, which the emulator wants anyway. |
| T5 | Fixed press timing | Detect when the game is ready for input | Some presses are swallowed during animations; the agent sees that in the next screenshot. Wasted steps, simple code. |
| T6 | JSONL and files | SQLite | Cross-run queries need a loader script. |
| T7 | Clean slate | Port the prototype's verified modules | Memory addresses, the screenshot side-effect workaround and the save-file workaround are re-derived and re-verified. See §12. |
| T8 | Scripted route builds the bedroom state | Hand-made state shared out of band | A hard-coded input script for the intro that must be rewritten per game and re-timed if adapter timing changes. |
| T9 | Agent-owned memory | Shared memory component | Memory experiments across agent types wait for a second agent. |
| T10 | Static HTML viewer plus emulator replay | A live web dashboard; or storing every emulated frame | Two tools instead of one. Live view is the emulator window plus console text, not one combined display. Smooth playback needs the ROM. |

## 12. What clean slate costs, and what to read anyway

The prototype already paid for some lessons that are properties of PyBoy and of the ROM,
not of its design. Re-deriving them is the price of D5; reading them first is free:

- PyBoy writes a `.ram` file beside the ROM unless told otherwise (`roms/pokemon_red.gb.ram`
  exists for this reason).
- PyBoy only draws while ticking with rendering on, so a side-effect-free `screen()`
  needs care.
- A PyBoy instance is not thread-safe.
- The Pokémon Red addresses for map, position, battle flag and party, with a method for
  checking each against the screen.

Reading that branch for these facts is fine; copying its code is not. The contract tests
in §10 exist to pin the first three down independently.

## 13. MVP scope

In the MVP (plan milestones M0–M6):

- uv project, CLI, TOML experiments, `.gitignore`, ruff, pre-commit, CI.
- Core: types, protocols, environment, runner, limits, trace with checkpoint writing,
  resources, assembly checks.
- PyBoy emulator adapter with an optional window; Pokémon Red game adapter with the reads
  `exit_house` needs (current map, player position).
- `screen` observation, `controller` actions with bounded sequences.
- Random agent, scripted agent, replay agent, one LLM agent (Claude through Pydantic AI)
  with its offline stub model.
- Markdown resources with pinned and catalog selection; a controls resource and a small
  Generation I set.
- `exit_house` scenario; `state build` for the bedroom state.
- `run --window`, `view`, `replay` (verify, window, GIF, save a state), `runs` (list and
  diff), `--set`, `--label`, `--trials`, `run --from`.
- Fakes, contract suite, opt-in ROM and live tests, a human check per milestone; README.

`view`, `runs` and replay verification come before the first paid run: a run we cannot
watch and explain is money spent on a stop reason.

After the MVP, before serious Brock attempts (plan milestone M7): the `brock` scenario
and the memory reads behind its milestones, `resume` with agent state, notes memory tuned
on real failures, a measured cost per decision.

Deferred: privileged text or structured observation (first candidate after M7), sequence
interrupts, input-readiness detection, macro actions and pathfinding, shared memory,
summarisation, a second real emulator or game, second production provider, JEV, RL or
training, SQLite or cross-run tooling, MP4 output, replay from a mid-run checkpoint,
`play` beyond a convenience, dashboard, parallel execution.

## 14. Implementation order

`docs/IMPLEMENTATION_PLAN.md` is the single source for milestones, acceptance criteria and
verification commands. In outline:

| Milestone | Content | Depends on |
| --- | --- | --- |
| M0 | Scaffold, `.gitignore` first | — |
| M1 | Walking skeleton on fake components: runner, limits, trace, config, random agent | M0 |
| M2 | PyBoy adapter, optional window, emulator contract suite | M1 |
| M3 | Pokémon Red, bedroom state, `exit_house`, scripted agent, `run --window` | M2 |
| M4 | `replay`, `view`, `runs`, labels and re-runs | M1 to build, M3 to verify on the ROM |
| M5 | Resources, LLM agent, stub model; offline | M1 |
| M6 | Live smoke test (run by a person), `--trials`, README | M3, M4, M5 |
| M7 | Brock readiness: milestones, `resume` | M6 |

M2–M3 (environment), M5 (agents and resources) and M4 (evaluation and tooling) can
proceed in parallel once M1's protocols are merged, which matches the three workstreams
in the brief.

Mapping to the acceptance criteria in `MVP_CONTEXT.md`: 1 → M0 and M6; 2 → M1 and M3;
3 → M5 and M6; 4 → M0, M1 and M5; 5 → M1, M3 and M4; 6 → M1 and M2; 7 → M6.

## 15. Changes made during implementation

Small refinements to the sketches above, each with the reason. None changes a boundary.

- `Game.rom_required` (M1): the fake game needs no ROM file; assembly skips ROM checks for it.
- `Environment.reset(rom, start_state)` instead of `reset(scenario)` (M1): assembly resolves
  and verifies the start state, so the environment never reads files.
- The milestone evaluator is concrete, in `core/evaluation.py` (M1): it is game-agnostic,
  predicates come from the scenario.
- Assembly passes the emulator's `buttons` to the action adapter's constructor (M1): the
  adapter's specs name the buttons before any emulator call.
- `observations/` in the run directory (M1): the agent's view is recorded separately from the
  true frame, as §9.1 requires, without duplicating identical screens.
- Agents that make no model calls (random, scripted) report a known cost of zero rather than
  `None` (M1): their cost is genuinely known, so they do not trip `cost_unknown`.
- Milestones are recorded independently when their predicate first holds; their order is
  not enforced (M1). Revisit for `brock` in M7.
- States are saved and loaded only with no button held (M2). A held button is part of a
  PyBoy state and queued inputs survive a load, so the PyBoy adapter refuses both while a
  button is held. The controller always ends an action with nothing held, so this never
  bites in a run.
- The PyBoy adapter renders the last frame of every `run` (M2). PyBoy's save state includes
  the screen buffer, so a run that skipped rendering would hash differently from one that
  rendered; rendering the final frame makes headless and windowed runs hash identically,
  which a test checks.
- The PyBoy adapter opens its window with `no_input=True` (M2): a key pressed in the window
  must not reach the game. A side effect is that closing the window does nothing; stop a
  run with Ctrl-C.
- `window_backend` option on the PyBoy adapter (M2), for tests only: it runs the window
  code path against PyBoy's null window.
- `Game.state_recipes()` (M3): a game provides its scripted state routes; `core/states.py`
  writes `states/<game>/<name>.state`, its sidecar and a `.png` of the screen, and checks the
  sidecar at assembly. The routes read memory to know when to move on; they are build tools,
  not agents.
- The bedroom state is the first controllable frame *after the map has faded in* (M3). At
  the first controllable frame the screen is still blank white, which would make a poor
  first observation.
- The scripted agent raises `AgentError` when its script runs out (M3), so a script that is
  too short ends with `agent_error` rather than repeating its last action.
- **Open (M3): warps are observed mid-transition.** On a door warp Pokémon Red writes
  `wCurMap` about 25 frames before it rewrites `wXCoord`/`wYCoord`, and the screen settles
  about 75 frames after the warp starts. A step that ends inside that window sees the new map
  id with the old map's coordinates, and a faded screen. `exit_house` therefore succeeds on
  a frame that still shows the house fading out. Position-based milestones (M7) could
  misfire in the same window. No RAM flag for "warp in progress" was found by a quick
  search; see the plan's status notes for the options.
- `replay`, `view` and `runs` live in `dunsparce/tools/` (M4): they read run directories
  and are not part of the core loop. Replay swaps the recorded agent for `ReplayAgent` after
  assembly and starts from the run's `start.state`, through the normal runner.
- `replay` exits 3 when the replay does not reproduce the recorded state hashes (M4),
  distinct from configuration errors (2) and crashes (1).
- `replay --video` wraps the emulator so it advances one frame at a time and keeps every
  n-th frame (M4); the GIF plays at emulated speed and is capped at about 1500 frames.
- `view.html#N` opens the viewer at step N (M4), so a step can be linked.
- **Screenshots are dropped in blocks, like history (M5).** §8.2 says images are kept only
  for the last `image_turns` turns. Taken literally, that replaces one old screenshot with a
  text stub on every request, which changes a message in the middle of the history each
  time and defeats prompt caching (a cache hit needs an exact prefix). Instead up to
  2 x `image_turns` turns carry a screenshot, then all but the last `image_turns` are
  stubbed at once, so the prefix stays byte-stable between cuts. A test checks it.
  `image_turns` must be at least 1.
- An agent may define `preflight()` (M5); `run` calls it before creating the run directory,
  so a missing API key is an exit-2 configuration error with no run directory. `check`
  does not call it, so `check` needs no key.
- `AgentContext.resources` carries the selected `ResourceCatalog` (M5). Resource
  directories come from the game, observation adapters and action adapter
  (`resources_path`), as §8.1 describes.
- The runner rewrites `run.json`'s `agent` entry at the end of a run (M5), so the model name
  the provider reported is recorded next to the one requested.
- `agent/exchanges.jsonl` replaces inline image bytes with a short description and a hash
  (M5), so an entry can be read; the images themselves are in `observations/`.
- **Observed (M6): thinking blocks and edited history.** Claude Haiku 5.5 thinks by
  default and binds each thinking block to the conversation prefix that produced it. On the
  first live run (11 steps, `success`), each request's history matched the previous one
  byte for byte except at the two screenshot batch cuts (steps 7 and 11). There Haiku 5.5
  dropped the replayed thinking blocks after the edit and Pydantic AI printed
  `AnthropicStaleThinkingBlockWarning`. The requests still succeeded: the model keeps its
  stated thoughts and actions and loses only its earlier hidden reasoning, once per cut.
  Prompt caching held between cuts (cache reads grew from 1,707 to 5,421 tokens) and fell
  back to the system prompt and tools at each cut. Accepted. The agent now records the
  warning in that step's `info` (`thinking_dropped`, `warnings`) instead of printing it, so it
  shows in `events.jsonl` and `view`.
- `run --trials N` records `group` and `trial` in each `run.json` (M6); `runs --diff`
  ignores both, since they are bookkeeping rather than configuration.
- Credentials (M6): Pydantic AI's Anthropic provider reads only `ANTHROPIC_API_KEY`, so the
  README documents a key in a gitignored `.env` (`uv run --env-file .env ...`). An
  `ant auth login` sign-in alone is not picked up by this path.
- Brock reads (M7): party count, badges and event flags. Every address was checked against
  pret's `pokered.sym`; event flag n is byte `wEventFlags + n // 8`, bit `n % 8`, as pret's
  macros compute it. Verified the mixed way the operator chose: party count and the event-flag
  mechanism by a real scripted route to the starter; badges by setting the byte in a test and
  checking the game's trainer card draws the Boulder Badge in slot 1 (and bit 1 in slot 2).
  The parcel and Brock flags use the same mechanism with flag numbers from pret's
  `event_constants.asm`; they were not reached by play.
- The Brock milestones are map ids and flags, not positions, so the map-change issue above
  (new map, old coordinates for about 25 frames) does not affect them.
- Ctrl-C is held while a step executes and is recorded (M7): the step finishes, its event and
  any checkpoint are written, then the run ends `interrupted`. A Ctrl-C while the agent is
  deciding still stops at once. If that step also reached success, success wins.
- A run that stops on a limit writes a final checkpoint (M7), so `resume` can continue it
  with a higher limit. `resume` needs the last recorded step to be checkpointed; resuming
  from an earlier checkpoint (which would discard recorded steps) is deferred.
- Agents save their state as of their last completed decision (M7): the LLM agent's history,
  notes and, for the stub, its script position; the random agent's generator; the scripted
  and replay agents' positions. A Ctrl-C during a model call therefore never saves half a
  decision; that decision's requests stay in `exchanges.jsonl` but not in the totals.
- `resume` appends to the same run directory and records `interventions` in `run.json`
  (M7); the viewer marks the step after which a run was resumed.
- **Settling before the screenshot (after M7).** The first Brock attempt showed the agent
  screenshots taken mid-animation: half-typed text, fades and scripted walks. It spent most
  decisions pressing A at text it could not yet read and misread scenes (it thought it was
  in Pallet Town while Oak was walking it into the lab). The controller now takes
  `settle_quiet_frames`: after each action the game runs, with no input, until no screen
  not already seen since the action ended has appeared for that many frames, or
  `settle_max_frames` pass. Exact stillness would never settle outdoors, where flowers and
  water animate about every 21 frames; idle animations cycle through screens already seen,
  while typing, fades and scrolling keep producing new ones. Measured on Red with 30 quiet
  frames: about 30 frames when idle, 70 after the stairs fade, about 190 through the front
  door, and every settled text box complete with its continue arrow. It reads only the
  screen, so the agent gets nothing a person could not see; it is recorded under
  `assistance.action_timing`. On in the LLM experiments, off by default and in the scripted
  and random baselines. This is the screen-based form of the input-readiness detection T5
  deferred; long sequences still run blind between presses (§3 item 3).
- With settling on, `exit_house` succeeds on a fully drawn Pallet Town, which resolves the
  M3 last-frame issue for those runs.
- **The bedroom state sets text speed FAST and battle animations OFF (after M7)**, through
  the title screen's OPTION menu, as any player may. It shortens the text and animations the
  agent waits through. The route checks `wOptions` (0xD355) before going on. The state's
  hash changed, so `run --from` refuses runs recorded from the old state.
- **Notes in three sections (after M7).** In 200 settled Brock steps the agent updated its
  one free-text scratchpad zero times and got lost on Route 1 repeating the same moves. The
  notes are now `goal` (long-term goal and milestones), `plan` (what it is doing and the next
  few steps, including what failed) and `world` (lasting facts about places). `update_notes`
  replaces only the sections it is given. The system prompt says when to update each.
  `agent.notes_nudge_turns` (0 = off) adds a reminder to the turn message after that many
  turns without an update. The notes and any reminder are part of each turn's message, so
  every kept turn carries a copy: Brock run 3 showed this doubles input tokens (open problem
  1 in `docs/reports/2026-12-29-first-brock-attempts.md`). `agent.notes_max_chars` is per
  section. All of it is configuration, so `runs --diff`
  shows it, and `assistance.memory` describes it. The viewer shows each step's notes as they
  stood then. Rejected for now: telling the agent whether its last action changed the screen
  (perception done for it), and an attempt log keyed by screen hash (screens rarely repeat
  exactly outdoors).
- **Note sections are configurable (after the first Brock attempts).** `agent.notes_sections`
  maps each section name to a `heading` and the `guidance` the prompt gives for it; the
  default is `goal`, `plan` and `world`. The definitions are recorded in the configuration and
  in `assistance.memory`, so `runs --diff` shows when two runs used different notes. The
  routing variant (`experiments/red_brock_haiku_route.toml`) replaces `plan` with `route`:
  where it is, where it is heading, the path,
  and every spot where a move did not move it, by direction and obstacle, to be checked
  before choosing a path. Its `world` guidance now says to add to the section, not restart
  it. The agent has to notice a blocked move from the screen itself; nothing tells it.
- `agent.notes = false` (after the first Brock attempts) removes notes entirely: no
  `update_notes` tool, no notes in the prompt or turn messages, no reminders. It makes the
  other notes options inert, so one experiment file runs with notes on and off by `--set`;
  `assistance.memory` then records `{"type": "none"}`. A call to `update_notes` while notes
  are off is treated as an unknown tool. Added to test whether notes help at all.
- Notes are off by default (29 Dec 2026, Srikanth's decision): `agent.notes` defaults to false.
  Experiments that are about notes set `notes = true` (`fake_llm_stub`,
  `red_exit_house_llm_stub`, `red_brock_haiku_route`); the other Haiku experiments keep their
  reminder setting, inert until `--set agent.notes=true`. Recorded runs are unaffected: their
  manifests hold the resolved config, and replay re-executes actions.
- Routing notes, measured (run 4, one run): the route section never recorded a blocked spot;
  its five updates were progress summaries. A press-by-press replay showed about two thirds
  of repeated blocked moves happen inside one action (a blind sequence such as UP x4 into a
  tree), which notes cannot fix; repeats across decisions were 10 in both runs 3 and 4.
- **Navigation contract and press outcomes (N1, `docs/NAVIGATION_PLAN.md`).** An optional
  game capability `nav(emu) -> NavState | None` (`core/navigation.py`): an opaque area key,
  grid `x`, `y`, `facing` as a (dx, dy) vector, `free` (a direction press now would be a
  walking move), the visible `cells` (grid coordinates, an opaque kind key, a rectangle in
  the emulator's screen pixels; empty when not free) and `moves` (button to direction). It is
  not part of the `Game` protocol: games without it still run, and `nav_reader(game)` finds
  it. Assembly passes it to the action adapter as `nav`, injected like `buttons`, so only
  adapters that take it get it. With it, `ControllerActions` records each press in
  `last_presses`: the button and, for a move button pressed while free, `moved`, `turned` or
  `blocked`, with the position before and after. It only reads memory, so state hashes and
  replays are unchanged. `StepResult.presses` carries the records; the runner writes them to
  each step event as `presses` and sums them in `NavStats` into `totals.navigation` (blocked
  presses, repeats within an action and across decisions, tiles visited, as defined in the
  report's method section); the counts go into checkpoints, so a resumed run ends with the
  same counts. The console's last line prints them. The agent sees nothing new in N1.
- Pokémon Red's `nav` (`games/pokemon_red/nav.py`): the map id as area; a walking tile is
  2x2 tiles of `wTileMap`, its kind the tileset id and those four tile ids hashed to 8 hex
  digits; the player stands in column 4, row 4 of the 10x9 grid (checked by a `rom` test: a
  press that only turns the player changes pixels only inside that cell, the sprite drawn
  4 pixels up). `free` is `memory.walking_free`: no battle (`wIsInBattle`), no text box or
  menu (`wFontLoaded` bit 0), no D-pad bit in `wJoyIgnore`, no simulated joypad
  (`wStatusFlags5` bit 7, `wSimulatedJoypadStatesIndex`), no step in progress
  (`wWalkCounter`). All checked against pret's `pokered.sym` and shown changing in `rom`
  tests, at the start menu, Oak's text and scripted walk, a step and the rival battle; each
  address moved by ±1 makes a test fail. An 8-frame press in a new direction turns and moves
  in one go, so `turned` occurs only when the turn is blocked.
- **`pokemon_red/route1_start` and `pokemon_red/viridian` (N1).** The state is built by a
  scripted route from the bedroom: out of the house, stopped by Oak, Charmander (no
  nickname), the rival battle fought by pressing A (won, with this ROM and PyBoy version),
  and out of the lab door: Pallet Town (12, 12) facing down, free. The route's stages are
  functions the `rom` tests reuse. The scenario has Brock's goal text, success on entering
  Viridian City (milestones `route_1`, `viridian_city`), 200 steps by default.
- The grid-world fake (`testing/gridworld.py`, game `gridworld`, emulator `gridworld`,
  platform `grid`): walls, a ledge, a sign with a text box, two areas joined by a door. It
  offers the contract with its own geometry (12-pixel cells, a 9x7 view), so every generic
  navigation feature is tested in the gate without a ROM. `tests/core/test_boundaries.py`
  now also checks that only `games/` imports `dunsparce.games`, that generic navigation code
  names no game, and that no hex literal in the Game Boy's 0x8000-0xFFFF range appears
  outside `games/pokemon_red/` (the homebrew test ROM, which defines its own memory, is
  exempt).
- **Closed-loop sequences and press reports (N2).** `actions.stop_on_blocked` ends a
  `press_buttons` sequence early: at a move button pressed while free that neither moved nor
  turned the player, when the area changes, or when walking stops (free turns false). After
  a press that leaves the player busy, the controller first lets up to
  `actions.busy_grace_frames` (default 30) frames pass for walking to resume: a ledge jump in
  Red takes 42 frames from the press, longer than one 24-frame press, and must not end the
  sequence. A sequence that starts while not free (text) is never cut, whatever it presses.
  `actions.report_presses` replaces "Done. The screen below shows the result." in the
  tool result with what each press did and why the sequence stopped. Both need the game's
  `nav`; without it, assembly fails naming the navigation capability. Both are recorded under
  `assistance.action_timing` only when on, so runs with them off keep their old manifests.
  The controller's `last_presses` became `last_report`, a `navigation.ActionReport`
  (presses, presses requested, stop reason, `show`). It reaches the agent as
  `Observation.last_action_report` (agents print it only when `show` is set) and the trace as
  each step's `presses` and `stopped_early`. Checkpoints store it, so the first turn after a
  resume tells the model the same thing an uninterrupted run would. With both switches off
  frame timing is unchanged; the report run 4 (200 steps) still replays verified.
- **Position as text (N3).** Observation adapter `nav` (`observations/nav.py`) adds a
  `privileged` json part, the game's `NavState` in compact form (each cell
  `[x, y, kind, left, top, right, bottom]`). It requires the `navigation` capability, which
  assembly grants a game that offers `nav`; otherwise it fails naming the game. The LLM agent
  never prints a part whose source is `nav`. `agent.navigation` is a table of switches
  (`position`, `map`, `move_to`, map size and routing costs; `agents/navigation.py`); any of
  them on makes the agent declare `requires_parts = {"nav": ...}`, which assembly checks,
  like the new `requires_actions`. `position = true` adds `Your position: Area 0, x=12,
  y=12, facing down.` to each turn and a paragraph to the system prompt (x grows right, y
  grows down, area numbers are arbitrary labels). With the switches off, requests are byte
  for byte the same as before, with or without the `nav` part (a test compares them,
  timestamps aside). The switches go to `assistance.navigation`, present only when one is
  on. The agent records the navigation text it showed in each step's `info.navigation`; the
  viewer shows it, and summarises the `nav` part instead of printing its cells.
- **Coordinates on the screenshot (N4).** `observation.screen.grid = true` makes the screen
  adapter draw each visible cell's outline (thin, translucent) and label x along the top row
  of cells and y along the left column, using only the cell rectangles and coordinates of the
  game's `NavState`. It draws only while `free`; text, menu and battle screens are unmarked.
  With the switch on the adapter requires the `navigation` capability. An adapter may expose
  an `assistance` mapping; assembly records any under `assistance.observation_aids` (absent
  when none, so older manifests are unchanged). `frames/` still holds the raw screen; the
  image the model saw is in `observations/`.
- **A map learned from play (N5).** `agents/navmap.py`, fed only by the `nav` part and the
  last action's press report (`Observation.last_action_report`, which the controller fills
  whenever the game offers `nav`, whether or not `report_presses` is on). Per area and cell:
  kind, stood on, and the directions it was entered or blocked from. A "turned" press is no
  evidence. Kind guesses are counted from the cells' own marks across all areas, so clearing
  a cell by standing on it also removes its block from the counts; a guess needs
  `agent.navigation.min_evidence` (default 2) tried cells. Beyond the plan's legend, `%` marks
  a cell entered from one side and blocked from another (a one-way ledge). The rendered text
  also lists the ways into the area that were used. Only the newest turn carries the map:
  when a turn is no longer newest, its map is replaced by a one-line stub (the cached prompt
  prefix then ends one turn earlier). The map is in the agent's checkpoint under `navmap`
  (absent when the switch is off), and under `assistance.memory.learned_map`. The viewer
  shows it unwrapped.
- **Routing with `move_to` (N6).** The controller offers `walk(buttons)` when
  `actions.walk = true` (up to `actions.max_walk`, default 30; always closed-loop; level
  `sequence`; needs `nav`). With `agent.navigation.move_to = true` the agent declares
  `requires_actions = {"walk": ...}`, hides `walk` from the model and offers
  `move_to(x, y)` in its place. It routes with Dijkstra (`NavMap.route`) with the configured
  costs (as built: over the known part of the area plus a margin of 2, with an edge that
  blocked costing `blocked_edge`, 1000; since the navigation study, over walkable cells
  only, see below). The map
  also learns where a move that went further than one cell landed (a jump), so a route down a
  ledge is one press. The decision's action is the `walk`, so replay needs no map; the
  planned route is in the step's `info.move_to` and the turn's checkpoint. No route, the
  current cell, or not free: the tool answers without acting (an internal call), and the
  model chooses again. The next turn says where the walk ended and why: arrived, blocked at a
  cell, area changed, interrupted, or cut at `max_walk`. `move_to` is recorded in
  `assistance.actions` with level `macro` and `via: walk` (agents may add such entries as
  `extra_actions`). The map is learned when either `map` or `move_to` is on.
- **After the navigation study (30 Dec 2026; `docs/reports/2026-12-29-navigation-study.md`).**
  - *A turn without a step is a block where the game does not turn in place.* `NavState`
    has `turns_in_place` (default true; written to JSON only when false). Red and the grid
    world set it false: there a press only turns the player when something is in the way, so
    `classify` calls it `blocked`. Closed loops stop at it, the map learns the wall, and the
    press report says "blocked (did not move)". In the study, 227 of 228 presses repeated
    right after a "turned" one were blocked.
  - *Routes use only cells known or guessed walkable.* `NavMap.route` enters a cell only if
    it was stood on or entered from that side, or is of a kind only ever entered (`+`); the
    destination may be any seen cell not known to block from that side. Unclear (`?`),
    likely-blocking (`x`) and never-seen cells are never on a route, so routes cannot leave
    a room through its blank border. The costs are now only `stood` (1) and `enterable` (2).
    A press that changes the area records the exit but no longer marks the cell ahead as
    entered (past an exit mat it is the blank edge, which then looked walkable). `move_to`
    therefore refuses more often early on; the stub experiment walks a few steps first.
  - *The start briefing.* `Scenario.briefing` is what a human player knows at the start
    that the screen does not show: from the part of the game the start state skipped, the
    box and the manual. The LLM agent shows it after the goal ("Where you start: ...") only
    with `agent.briefing = true`, and the assistance block then records it under `briefing`;
    assembly refuses the switch for a scenario without one. Red's bedroom scenarios say the
    player is at home in Pallet Town and that Pewter City is a different town;
    `pokemon_red/viridian` says the player has a starter and is outside Oak's lab.
  - *The controls reference (version 2)* no longer says a first press may only turn the
    player and a second is needed to move; in Red a press turns and steps, and a press that
    only turns means the way is blocked.
- Ruff excludes Markdown (M0): current ruff formats Python inside Markdown code blocks and
  would rewrite these sketches.

## 16. Decisions taken and still open

Taken with Srikanth on 28 Dec 2026: clean slate (D5); runner-owned loop (D1); Claude
through Pydantic AI for the MVP, with provider and local-model swapping and JEV as
long-term requirements (D2, D3); screenshot by default with optional privileged views
(D4); cost reduction beyond bounded sequences and a bounded context only if measurement
shows the need; replay and viewing with the agent's thoughts are core requirements;
an optional live window during a run is in the MVP; the bedroom start state is built by
a scripted route.

Open, none blocking M0–M5:

1. **JEV's contract.** Chat-style endpoint, or its own observation and action interface?
   Decides whether it is a model string or an `Agent` implementation.
2. **Credentials and spend.** Whose Anthropic key runs the live tests, and is the brief's
   $10–20 per experiment the cap for Brock attempts?
3. **Model for Brock attempts.** Haiku 5.5 is the proposed default for smoke tests because
   it is cheap. Which model the first real attempts use should follow the first measured
   cost per decision.
4. **Platforms.** Development here is WSL2. If a collaborator is on macOS or native
   Windows, the window options and CI need a second look.
5. **Ownership** of the three workstreams.
