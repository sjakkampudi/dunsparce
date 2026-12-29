# Dunsparce MVP — implementation plan

Source of truth for interfaces: `docs/DESIGN.md` (section numbers below refer to it).

## Status (updated 28 Dec 2026)

| Milestone | State | Verified |
| --- | --- | --- |
| M0 Scaffold | Done, committed | Gate green. Human-check commands pre-checked by the agent; awaiting the person's check. |
| M1 Walking skeleton | Done, committed | Gate green (50 tests). Human-check commands pre-checked by the agent (one frame viewed, traces compared by script); awaiting the person's check. |
| M2 Real emulator | Done, checked by the person, committed | Gate green (74 tests). `pytest -k contract -v` pre-checked by the agent: 16 passed, 8 contract tests × 2 emulators. `roms/` unchanged across the full test run. Planting a rendering regression makes the window-hash tests fail. |
| M3 Pokémon Red end to end | Done, checked by the person, committed; human check amended for the warp fade (see notes) | Gate green (94 passed, 8 `rom` skipped). The state-file start path (`state build`, sidecar checks, assembly, runner start) is also covered offline on the fake game (`counter/from_state`); no generic test refers to Pokémon. Pre-checked by the agent: `state build` twice gives the same hash; `pytest -m rom -v` 8 passed; scripted run ends `success`; `--window` opened a real SDL window (10 s real time; the agent cannot see it) with the same final state hash as headless; random 30 steps ends `step_limit`; missing ROM exits 2 naming it (checked with `--set rom.path`, not by moving the ROM). Without the ROM, the gate passes and `-m rom` reports 8 skipped. Each memory address changed by ±1 makes the `rom` tests fail. `dunsparce play` skipped (optional). |
| M4 Watch and compare | Done, checked by the person, committed | Gate green. Pre-checked by the agent on fakes and on the ROM: `runs` lists every run; `view` rendered in headless Chrome (start frame, step 10 and the final step show frame, thought, action, usage, the agent's view and milestones); `replay` prints `verified 6 steps` for the scripted Red run; `replay --window` opened a real window (10 s; the agent cannot see it) and echoed each decision; `--video` wrote a captioned GIF (frames inspected); an edited action is caught at its step with exit 3; `runs --diff` on `--label a` vs `--label b --set actions.max_sequence=5` prints exactly those two keys. |
| M5 LLM agent, offline | Done, checked by the person, committed; one human-check line amended (screenshots dropped in blocks, see notes) | Gate green (158 passed, 11 `rom` skipped; `-m rom` 11 passed). `grep -rl pydantic_ai src/dunsparce --include=*.py` prints only `agents/llm.py` and `agents/llm_stub.py`. Pre-checked by the agent: the stub Red run with `--window` ends `success` (real window, the agent cannot see it); `view` rendered in headless Chrome shows thoughts, the resource read and the rejected action on their steps, with running tokens and cost; `run.json` records model `stub`, resource ids and hashes, `screen` as `human`, the controller actions and memory `notes`; `exchanges.jsonl` has one entry per request with the goal and controls in the system prompt; `spend_usd=0.001` stops with `spend_limit`; `price=none` with a spend limit is refused at assembly (exit 2); without `ANTHROPIC_API_KEY`, `check` passes and `run` exits 2 naming the key, with no run directory. |
| M6 Live smoke test and README | Done, checked by the person, committed; README cost table left blank (see notes) | Gate green (164 passed, 12 skipped). Agent checks: `pytest -m live` skipped without `DUNSPARCE_LIVE=1`; `--trials 3` gave seeds 0, 1, 2 and one group id; every README command needing no key run from a fresh clone. Person's live checks: the live test, a 30-step Haiku 5.5 run (`success` in 11 steps, 12 requests, $0.0043, reported model `claude-haiku-5-5`), `view` and `replay`. |
| After M7: observation timing | Done, checked by the person (Brock run 2), committed | From the first Brock attempt (189 steps, starter reached, $0.084): screenshots were taken mid-animation. Added settle-until-still to the controller (on in the LLM experiments) and FAST text with battle animations OFF in the bedroom state (design §15). Gate green (183 passed, 18 skipped); `-m rom` 17 passed; turning settling off makes the new ROM settle test fail. |
| After M7: routing notes and notes off | Done, checked by the person (run 5 and the no-notes trials), committed | Note sections configurable (`agent.notes_sections`); routing variant in `experiments/red_brock_haiku_route.toml` (run 4: Viridian at step 197, no blocked spots ever noted, repeats unchanged). `agent.notes = false` for testing whether notes help (design §15). Gate green (199 passed, 18 skipped); `-m rom` 17 passed. |
| After M7: notes for planning | Done, checked by the person (Brock run 3), committed; findings in `docs/reports/2026-12-29-first-brock-attempts.md` | From the second Brock attempt (200 steps, Route 1, $0.071, zero notes updates, lost near the Route 1 ledges): notes split into goal, plan and world, with update rules and a configurable nudge (design §15), on at 10 turns in the Haiku experiments. Gate green (189 passed, 18 skipped); `-m rom` 17 passed. |
| M7 Brock readiness | Done, checked by the person, committed | Gate green (176 passed, 16 skipped); `-m rom` 15 passed. New reads (party count, badges, starter, parcel and Brock flags) verified the mixed way (design §15); each new address and flag number changed by ±1 makes a test fail. The fake interrupt-and-resume test matches an uninterrupted run in totals, every step's state hash and the final hash; the same holds on the ROM for the scripted and stub Red runs. `dunsparce check experiments/red_brock_haiku.toml` exits 0 without a key. Pre-checked by the agent: the stub run with `--window`, Ctrl-C at step 4 (sent by `timeout -s INT`), `resume --window` continued and ended `success`, `run.json` records one intervention, replay verifies. |

Notes and open issues found so far:

- Design §2 says a prototype `.venv` exists; none was present. `uv sync` created a fresh one
  (Python 3.12.13, PyBoy 2.9.1, pydantic-ai-slim 2.85.0).
- Pytest exits 5 when it collects nothing, so the M0 gate needs at least one test; M0 ships
  two CLI smoke tests.
- Ruff now formats Python inside Markdown and its defaults include `BLE`/`S` rules. Markdown
  is excluded from ruff; the three deliberate broad `except` clauses are marked `noqa` with
  a reason.
- Interface refinements are listed in design §15. None crosses a boundary.
- Run ids have one-second resolution plus a random suffix, so `ls runs/` is not strictly
  chronological within a second. `dunsparce runs` sorts by `started_at`, which also had
  one-second resolution until a fix after M4 (now milliseconds): before it, two runs started
  in the same second could be listed in the wrong order, and `test_runs_lists_each_run`
  failed intermittently. It passed in the working copy at commit time and failed in the
  clean-worktree check that followed.
- A display is available in this WSL2 environment (`DISPLAY=:0`, WSLg), so the M3/M4 window
  checks may be executable by the agent rather than only by a person.
- M2: PyBoy hashes depend on whether the last frame of a tick was rendered, and refuse
  save/load while a button is held; see design §15. CI on GitHub passed on the first push
  (commit 06710c3), PyBoy tests included, with no display.
- **M3 open issue: the last frame of `exit_house` shows the house fading out, not Pallet
  Town.** The human check "The last PNG in `runs/<id>/frames/` shows Pallet Town" fails as
  written. Cause: design §15, warps observed mid-transition. Options:
  (a) keep success as designed ("current map is Pallet Town") and change the check to expect
  the fade; (b) a Pokémon-specific predicate that
  also requires the coordinates to have been rewritten; (c) find and cite a pret/pokered
  flag for "warp in progress" and expose it in `Game.state`; (d) input-readiness / settle
  detection in the controller, which the design defers (T5). Decided by the operator on
  28 Dec 2026: (a). Revisit with (c) before M7's position-based milestones.
- M4: in the label check, run `b` (`max_sequence=5`) ends with `agent_error`, not
  `success`: the script's first action presses six buttons, which the controller now rejects,
  so the script runs out before the door. That is correct behaviour; the diff is unaffected.
- M5: screenshots in the LLM context are dropped in blocks instead of one per turn, so
  prompt caching survives (design §15). This changes the M5 human-check line about
  `image_turns`; amended above.
- M5 risk, observed in M6: at each screenshot batch cut Haiku 5.5 drops the replayed
  thinking blocks and Pydantic AI warns (`AnthropicStaleThinkingBlockWarning`); requests
  still succeed (design §15). The first live 30-step run ended `success` in 11 steps for
  $0.0043.
- M6: the README's measured-cost table is still a placeholder. The operator chose not to
  fill it in yet. The first live run measured about 4,535 input tokens (cached included),
  451 output tokens and $0.00039 per decision; design §3 item 2's image-token estimate is
  still unconfirmed.
- M7: the parcel and Brock flags are verified only through the shared flag mechanism and
  pret's flag numbers, not by reaching them in play (the operator's choice of the mixed
  approach). The first real Brock attempt is the operator's decision and spend.
- Commits: one per milestone, made only after the operator has run its human check (decided 28 Dec 2026). M0 and M1 were committed before that rule.
- "Pre-checked by the agent" means the agent ran the human-check commands and read the
  output. It does not replace the person's check.

## Ground rules for the executing agent

- Work on `playground/srikanths-mvp`. Clean slate: `origin/test-bootstrap` may be read for PyBoy and ROM facts, never copied from.
- Milestones are ordered; finish and verify one before starting the next. One commit per milestone, only if the operator has authorized commits.
- Every milestone ends green on the **gate**: `uv run ruff check && uv run ruff format --check && uv run pytest`.
- The gate must pass with no ROM, no network and no API key, and must cost nothing.
- Never stage ROMs, saves, states, runs or `.env`. Never download a ROM.
- Build only what the milestone names. If the design describes something no milestone asks for, leave it out.
- If a design interface proves wrong in practice, change the code and update `docs/DESIGN.md` in the same commit, with one line on why.
- You cannot call a real model and may not have a display. Never try to; never fake the result. Anything needing a key or a window is built, covered by an offline test where possible, and listed as "not executed" in your report.
- Each milestone has a **Human check**: commands a person runs and what they should see. Make those commands work exactly as written; they are part of acceptance. Stop after each milestone so the person can run them.
- In the final report, list which ROM, window and live checks were actually executed and which were skipped.

## M0 — Scaffold

Depends on: nothing.

- Add `.gitignore` **first** and alone: `.venv/`, `__pycache__/`, `roms/`, `states/`, `runs/`, `*.gb`, `*.gbc`, `*.ram`, `*.rtc`, `*.state`, `.env`, `*:Zone.Identifier`.
- `pyproject.toml` (uv, `src/` layout, Python ≥ 3.12): runtime deps `pyboy`, `pillow`, `pydantic`, `pydantic-ai-slim[anthropic]`; dev deps `pytest`, `ruff`, `pre-commit`. Entry point `dunsparce = dunsparce.cli:main`.
- Pytest markers `rom` and `live`, both skipped by default. `.pre-commit-config.yaml` running ruff. `.github/workflows/ci.yml` running the gate.
- Empty package with `dunsparce --help`.

Accept: `git status --short` lists nothing under `roms/`; `uv sync` succeeds; gate passes; `uv run dunsparce --help` exits 0.

Human check: `git status --short` (no ROM or `.ram` listed); `uv sync && uv run dunsparce --help` (usage text); `uv run pytest` (passes, nothing collected is fine).

## M1 — Walking skeleton on fakes

Depends on: M0. Design §5, §6, §7, §9.

- `core/types.py`, `core/protocols.py`: only the types the loop touches (Observation, Part, Action, ActionSpec, Decision with `thought`, Usage, Progress, StopReason, Scenario, Limits).
- `core/environment.py`, `core/runner.py`, `core/limits.py`.
- `core/trace.py`: run directory, `run.json`, `events.jsonl`, a frame per step, `start.state`, emulator-state hash per step, checkpoints every N steps, console sink.
- `core/config.py` and `core/registry.py`: TOML to Pydantic models, `assemble()` reporting all incompatibilities at once, `--set key=value`.
- `testing/`: `FakeEmulator` (its synthetic screen draws the counter, so frames visibly change), `CounterGame` (press A *n* times to win) with one scenario.
- `actions/controller.py`, `observations/screen.py`, `agents/random.py` (seeded).
- CLI `run` and `check`. `experiments/fake_random.toml`.
- Tests: each stop reason; limit arithmetic; unknown cost with a spend limit (assembly error and runtime `cost_unknown`); invalid action handling and the consecutive limit; Ctrl-C writes a checkpoint; missing and misspelt config keys; each compatibility error; manifest and event schema; an AST test that `core/` imports nothing from `pyboy`, `pydantic_ai`, `games`, `emulators`, `agents`.

Accept: `uv run dunsparce run experiments/fake_random.toml` exits 0 and writes `runs/<id>/` with `run.json`, `events.jsonl`, frames and a stop reason; `uv run dunsparce check experiments/fake_random.toml` exits 0; a broken config exits 2 with every problem listed; gate passes.

Human check:
- `uv run dunsparce run experiments/fake_random.toml`: the console prints one line per step with the action, then a stop reason and the run directory.
- Open `runs/<id>/run.json` and a few `frames/*.png`: config, seed and stop reason are there; the counter in the frames goes up.
- `uv run dunsparce run experiments/fake_random.toml --set limits.steps=3`: stops with `step_limit` after 3 steps.
- `uv run dunsparce run experiments/fake_random.toml --set agent.type=nope --set limits.steps=0`: exits 2 and names both problems.
- Run it twice with the same seed: the two `events.jsonl` files have the same actions and state hashes.

## M2 — Real emulator

Depends on: M1. Design §5.2, §12.

- `emulators/pyboy.py`: headless, ROM loaded from bytes so no `.ram` is read or written, `run(frames, held)`, side-effect-free `screen()`, `read`, `save_state`, `load_state`. Record PyBoy's version.
- Optional window: a `window` option on the adapter opens PyBoy's SDL window and runs at real-time speed while frames advance (configurable `speed`); default stays headless at full speed. The runner and core know nothing about it.
- A test fixture that assembles a tiny homebrew cartridge (a few bytes that copy joypad state to RAM). No commercial ROM.
- `testing/emulator_contract.py`: one parametrised suite run against the fake and PyBoy: determinism by state hash, state round-trip, `screen()` and `read()` do not change the future, held buttons reach the program, no file appears beside the ROM.
- One offline test builds the PyBoy adapter with the window option against PyBoy's null window, to prove the option does not change state hashes. Opening a real window is the human's check in M3.

Accept: `uv run pytest -k contract -v` shows the suite passing for both implementations; gate passes.

Human check: `uv run pytest -k contract -v` (each contract test listed twice, once per emulator, all passed); `ls roms/` before and after the full test run (no new files).

## M3 — Pokémon Red end to end

Depends on: M2. Design §5.3, §5.6.

- `games/pokemon_red/game.py`: `identify` accepts only SHA-1 `ea9bcae617fdf159b045185467ae58b2e4a48b9a`.
- `games/pokemon_red/memory.py`: only current map, player x and y. Each address cites its pret/pokered symbol and has a `rom` test that checks it at two known points.
- State handling: `states/` with sidecar JSON (ROM SHA-1, emulator name and version, how made); mismatch is an assembly error.
- `dunsparce state build pokemon_red/bedroom`: a scripted input route from power-on to the first controllable frame in the bedroom. This is required because the executing agent cannot play by hand. `dunsparce play` (SDL window, hotkey to save a state) is optional in this milestone; skip it if no display is available and say so.
- Scenario `pokemon_red/exit_house`: start bedroom state, success when the current map is Pallet Town.
- `agents/scripted.py`: plays a fixed action list from the config. `experiments/red_exit_house_scripted.toml` and `red_exit_house_random.toml`.
- Live window: `dunsparce run <exp> --window` (same as `--set emulator.window=true`) shows the game as the agent plays, with step, thought and action printed in the terminal by the console sink. The picture holds still while the agent is deciding. Recorded in `run.json` as a display setting, not as assistance; state hashes must be identical with and without it.
- ROM path from config or `DUNSPARCE_ROM`; a missing or wrong ROM is a clear exit-2 error.

Accept (ROM present): `uv run dunsparce state build pokemon_red/bedroom` writes the state and sidecar; `uv run pytest -m rom` passes; `uv run dunsparce run experiments/red_exit_house_scripted.toml` ends with `success`; the random experiment ends with `step_limit`; the same scripted run with `--window` shows the game and produces the same final state hash as the headless run (if no display exists, report it as unexecuted). Accept (no ROM): the same tests report as skipped and the gate passes.

Human check (needs the ROM at `roms/pokemon_red.gb`, no key):
- `uv run dunsparce state build pokemon_red/bedroom`: prints the state path and its hash. Run it again: same hash.
- `uv run pytest -m rom -v`: passes, nothing skipped.
- `uv run dunsparce run experiments/red_exit_house_scripted.toml --window`: a Game Boy window opens, the player walks downstairs and out of the front door, the console prints each step, the run ends with `success`.
- The last PNG in `runs/<id>/frames/` shows the house fading out: success is judged from memory the moment the map becomes Pallet Town, before the screen fades in (decided 28 Dec 2026, option (a) below). Replay (M4) also ends on that frame, since it stops at the last recorded step.
- `uv run dunsparce run experiments/red_exit_house_random.toml --set limits.steps=30`: ends with `step_limit`; frames show the player wandering.
- `mv roms/pokemon_red.gb /tmp/ && uv run dunsparce check experiments/red_exit_house_scripted.toml; mv /tmp/pokemon_red.gb roms/`: exit 2 with a message naming the missing ROM.

## M4 — Watch and compare

Depends on: M1 (build on fakes), M3 (verify on the ROM). Design §7, §9.1.

- `agents/replay.py` and `dunsparce replay <run>`: re-execute recorded actions from `start.state` through the normal runner, compare the state hash at every step, report the first mismatching step, exit non-zero on mismatch.
- `replay --window` (SDL, thought and action printed to the terminal per decision, `--speed`), `--video out.gif`, `--to-step N --save-state <path>`.
- `dunsparce view <run>`: one self-contained `view.html` with frame, thought, action, action error, running cost and milestones per step; keyboard stepping, slider, play. No server, no framework. Must work on finished, interrupted and empty runs.
- `dunsparce runs` (one line per run from `run.json`) and `runs --diff A B`. `run --label`, `run --from <run>`.
- Tests on fakes: replay matches; a tampered action is caught at the right step; `view.html` contains each step's thought and action; `runs --diff` names the changed key.

Accept: after `uv run dunsparce run experiments/fake_random.toml`, `uv run dunsparce replay runs/<id>` exits 0 and `uv run dunsparce view runs/<id> --no-open` writes `view.html`; with the ROM, replaying the M3 scripted run verifies and `--video` writes a file; gate passes. If no display exists, `--window` is implemented but reported as unexecuted. The random and scripted agents put a short `thought` on each decision ("random choice", or the script's own comment per action) so that thoughts are visible here, before any model exists.

Human check (no key):
- `uv run dunsparce runs`: one line per earlier run with scenario, agent, stop reason, steps, cost.
- `uv run dunsparce view runs/<scripted Red run>`: a page opens; arrow keys step through frames, and each step shows its thought and action; the final step shows the `success` milestone.
- `uv run dunsparce replay runs/<scripted Red run>`: prints "verified N steps".
- `uv run dunsparce replay runs/<scripted Red run> --window`: the walk plays smoothly in a window while the terminal prints thought and action per decision.
- `uv run dunsparce replay runs/<scripted Red run> --video /tmp/run.gif`: the GIF plays with captions.
- Edit one action in a copy of a run's `events.jsonl`, replay the copy: non-zero exit naming that step.
- Run the scripted experiment with `--label a` and again with `--label b --set actions.max_sequence=5`; `uv run dunsparce runs --diff <a> <b>` prints exactly the label and that key.

## M5 — LLM agent, offline

Depends on: M1. Can be built in parallel with M2–M4. Design §8.

- `core/resources.py`: Markdown with front matter, `pinned` and `catalog` selection, id, version and SHA-256 into the manifest. Assistance block derived from the assembled components.
- `games/pokemon_red/resources/controls.md` and two or three short Generation I files. Write them fresh.
- `agents/llm.py`, the only module importing `pydantic_ai`: single-request API, own message list, action tools from `ActionSpec`s, internal `read_resource` and `update_notes`, a stated thought per decision into `Decision.thought`, exchanges to `agent/exchanges.jsonl`, block-wise history trimming, images for the last `image_turns` only, bounded retries then `AgentError`, cost `None` when the model has no price.
- Tests with Pydantic AI's function and test models: tool call to Action; internal tool then action; malformed output then invalid action; retry then `AgentError`; usage and cost summed across requests; unpriced model with a spend limit; trimming keeps the prefix stable; thought appears in the event and in `view.html`.
- `agents/llm_stub.py`: `model = "stub"`, a scripted model built on Pydantic AI's function model (design §8.2). It returns the (thought, tool call) pairs listed under `[agent.stub]` in the experiment, then repeats the last; reports token counts and a configurable price or no price. The rest of the path is the real agent. `agent.explain = false` drops the request for a stated thought.
- `experiments/fake_llm_stub.toml` (fake game) and `experiments/red_exit_house_llm_stub.toml` (stub script that walks out of the house, including one `read_resource` call, one `update_notes` call and one deliberately invalid action).
- `experiments/red_exit_house_haiku.toml` (model `anthropic:claude-haiku-5-5`, 200 steps, $2). `dunsparce check` on it must pass without a key; a missing key is reported only by `run`, as an exit-2 error before any step.

Accept: `uv run pytest tests/agents -v` passes offline; `uv run dunsparce run experiments/fake_llm_stub.toml` writes thoughts, resources and usage to the trace; `grep -rl pydantic_ai src/dunsparce --include=*.py` prints only `agents/llm.py` and `agents/llm_stub.py`; gate passes.

Human check (ROM, no key, no spend):
- `uv run dunsparce run experiments/red_exit_house_llm_stub.toml --window`: the game plays in the window; the console shows the stub's thought before each action, the resource read, the rejected action with its error, and ends with `success`.
- `uv run dunsparce view runs/<id>`: thoughts, the resource read and the rejected action appear on their steps; the running token and cost figures increase.
- `runs/<id>/run.json`: model is recorded as `stub`; the resources list has ids and hashes; the assistance block lists the screen part as `human` and the controller actions.
- `runs/<id>/agent/exchanges.jsonl`: one entry per model request, with the full prompt. Read one: the system prompt contains the goal and the pinned controls resource. Screenshots are dropped in blocks (design §15): at most 2 x `image_turns` turns carry one, and after a cut only the last `image_turns` do. In this 7-step run, the step-7 entry shows screenshots on only its last three turns.
- `uv run dunsparce run experiments/red_exit_house_llm_stub.toml --set limits.spend_usd=0.001`: stops with `spend_limit`.
- Same with `--set agent.stub.price=none --set limits.spend_usd=1`: refuses at assembly, or stops with `cost_unknown`, as the design specifies.
- `env -u ANTHROPIC_API_KEY uv run dunsparce run experiments/red_exit_house_haiku.toml`: exit 2, message names the missing key, no run directory with steps.

## M6 — Live smoke test and README

Depends on: M3, M4, M5. The executing agent builds everything here and runs none of the paid parts. A person with `ANTHROPIC_API_KEY` runs the human check; until they have, the MVP is "built, live path unverified".

- `tests/live/test_smoke.py` (marker `live`, needs `DUNSPARCE_LIVE=1`): five decisions on `exit_house`, $0.05 cap, asserts valid actions, non-null cost and a thought per step.
- `run --trials N` (seeds `seed … seed+N-1`, shared `group` id).
- README: install, ROM setup, state build, fake run, scripted Red run, live run, view, replay, runs, how to pursue Brock, what CI does and does not cover.
- README documents loading the key from a gitignored `.env` (`uv run --env-file .env dunsparce run ...`).
- Leave a clearly marked placeholder in the README for measured tokens and cost per decision; the person fills it in after the first live run and corrects the estimate in design §3 item 2.

Accept (agent): the gate passes; `uv run pytest -m live` without `DUNSPARCE_LIVE=1` reports the test as skipped; `--trials 3` on the fake experiment writes three run directories with seeds 0, 1, 2 and one group id; every README command that needs no key has been run from a fresh clone; the report states that the live test was not executed.

Human check (needs a key; expected spend well under $1):
- `DUNSPARCE_LIVE=1 uv run --env-file .env pytest -m live -v`: passes.
- `uv run --env-file .env dunsparce run experiments/red_exit_house_haiku.toml --set limits.steps=30 --set limits.spend_usd=0.50 --window`: the model plays; its thoughts print before each action; it stops on `success` or a limit.
- `uv run dunsparce view runs/<id>`: thoughts are the model's own and match what the screen shows; cost is a number, not "unknown".
- `uv run dunsparce replay runs/<id>`: verifies.
- `run.json` shows the model name the provider reported.
- Note tokens and cost per decision from `run.json` into the README placeholder.

**MVP is complete here**, once the M6 human check has been run. Criteria in `MVP_CONTEXT.md` map to milestones as: 1 → M0, M6; 2 → M1, M3; 3 → M5, M6; 4 → M0, M1, M5; 5 → M1, M3, M4; 6 → M1, M2; 7 → M6.

## M7 — Brock readiness (after the MVP)

Depends on: M6.

- Memory reads for badges, party count and the flags behind the ordered milestones (starter, Viridian City, parcel delivered, Viridian Forest, Pewter City, Boulder Badge), each with a `rom` test.
- Scenario `pokemon_red/brock`. `Agent.save` and `load` for the LLM agent; `dunsparce resume <run>`, recorded as an operator intervention.
- Test: a long scripted run interrupted and resumed has the same totals and final state hash as an uninterrupted one.

Accept: `uv run pytest -m rom` passes including the new reads; the interrupt-and-resume test passes; `uv run dunsparce check experiments/red_brock_haiku.toml` exits 0. Running the attempt itself is the operator's decision and spend.

Human check: start `uv run dunsparce run experiments/red_exit_house_llm_stub.toml --window`, press Ctrl-C midway (ends `interrupted`), then `uv run dunsparce resume runs/<id>`: play continues from the same spot and ends with `success`; `run.json` records one operator intervention.

## Not in this plan

Privileged text observation, MP4 output, replay from a mid-run checkpoint, sequence interrupts, macro actions, shared memory, summarisation, a second real game or emulator, a second provider, JEV, SQLite, dashboards. See design §13.

## Decisions settled while planning (now also in the design)

- The standard start state is built by a scripted route, so anyone (including an agent) can regenerate it. Hand capture through `play` stays optional.
- A live window during `run` is in the MVP as an option (M2 adapter support, M3 CLI flag). Real-time playback makes runs slower in wall-clock terms, so `wall_seconds` limits bite sooner with the window on.
- A stub model (`model = "stub"`) lets the whole LLM-agent path be run, watched and replayed from the CLI with no key.
- Replay and the viewer come after the first real-ROM run (M3), and before any paid run.
