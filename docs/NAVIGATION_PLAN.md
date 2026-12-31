# Navigation plan: position, learned obstacles, a remembered map and routing

Written 29 Dec 2026 for an implementing agent. It follows `docs/reports/2026-12-29-first-brock-attempts.md` and extends `docs/IMPLEMENTATION_PLAN.md` (milestones M0 to M7 are done).

## Status

- N1: built and committed (29 Dec 2026); the operator's human check is pending. Gate green; `-m rom` green; each new address ±1 fails a `rom` test.
- N2: built and committed (29 Dec 2026); the operator's human check is pending. Human check:
  `uv run dunsparce run experiments/red_viridian_llm_stub.toml --window --set actions.stop_on_blocked=true --set actions.report_presses=true`
  (step 1 stops at the fence after one press). Paid batch: `--label nav-closed-loop` with the
  same two `--set`s on `experiments/red_viridian_haiku.toml`.
- N3: built and committed; the operator's human check is pending. Human check: the stub run
  with `--set 'observation.parts=["screen","nav"]' --set agent.navigation.position=true`,
  then `uv run dunsparce view runs/<id>`. Paid batch: `--label nav-position` (N2's `--set`s
  plus these two).
- 29 Dec 2026, the operator: they will check the milestones only once the whole plan is
  done. The agent runs each human check itself and goes on; paid batches wait for N7.
  Agent's checks of N1 to N3: the grid-world and Red stub runs with all N2 and N3 switches
  on stop at the first blocked press, report each press and show the position line.
- N4: built and committed. Agent's check: a Red sample at scale 3, read by eye, is legible
  and names the player's tile correctly; gate and `-m rom` green. The image the model sees is
  in `observations/`, not `frames/` (raw screen). Paid batch: `--label nav-grid` (N3's
  `--set`s plus `--set observation.screen.grid=true`).
- N5: built and committed. Agent's check: the Red stub run with the map on records the
  Pallet-to-Route-1 exit at the right cells and the map renders sensibly; gate and `-m rom`
  green. Paid batch: `--label nav-map` (N4's `--set`s plus `--set agent.navigation.map=true`).
- N6: built and committed. Agent's check: `experiments/red_viridian_move_to_stub.toml` (all
  aids on) is blocked twice by buildings, then routes around them to the north edge of Pallet
  Town in four `move_to` calls and walks onto Route 1; replay verifies all 6 steps. Gate and
  `-m rom` green. Paid batch: `--label nav-route` (N5's `--set`s plus
  `--set actions.walk=true --set agent.navigation.move_to=true`).
- 29 Dec 2026, the operator: notes are off by default (`agent.notes = false`), so every rung
  of N7 runs without notes and the extra batch tests notes on instead.
- N7: run on 29 and 30 Dec as five 200-step batches on `pokemon_red/brock` (R1 to R5,
  25 runs, $2.96), against the notes study's no-notes group as baseline; the notes-on batch
  was not run. Findings and open problems are in
  `docs/reports/2026-12-29-navigation-study.md`. No code was changed.
- 30 Dec 2026, after the study (DESIGN §15): a turn without a step is a block in Red;
  `move_to` routes only over cells known or guessed walkable; the scenario briefing
  (`agent.briefing`); the controls reference corrected. Agent's check: gate and `-m rom`
  green; `experiments/red_viridian_move_to_stub.toml` walks four steps by hand, then three
  `move_to` hops to the north edge of Pallet Town and onto Route 1 with no blocks; replay
  verifies all 6 steps. Next: paid batches R3 and R5 with the fixes, and R5 with notes.

## Goal

Make Claude Haiku 5.5 navigate Pokémon Red efficiently, and measure which aid does it. The report found:

- Navigation is the bottleneck: the best runs reach Viridian City only near step 190 of 200.
- Two thirds to three quarters of repeated blocked moves happen inside one multi-press action, where the agent cannot see what each press did.
- The agent's own notes do not work as spatial memory: asked to record blocked spots, it recorded none.

## Fairness rule (the operator's; it overrides anything below)

The agent must not be given information a human player does not have.

- **Allowed:** any re-encoding of what is on the screen.
- **Allowed:** game memory that only aids localization: the player's coordinates, facing and which area they are in.
- **Allowed:** anything the harness or the model builds from the agent's own play in the same run.
- **Not allowed:** passability or collision data from game memory. It must be learned from the agent's own moves and carried to untried tiles by their similarity to tiles already tried.
- **Not allowed:** anything prepared offline, such as pre-built maps, routes or tile meanings.

If a step seems to need something outside this rule, stop and ask the operator.

## What prior work shows (brief; four searches, three pages read)

- Maps, exploration memory and a pathfinder are the standard solution: Gemini Plays Pokémon (text minimap with fog of war, BFS pathfinder), the PokéAgent Challenge reference system (A* subagent), an MCP scaffold (walkable/wall/unknown map with A*).
- The harnesses I found read passability from game memory; one author called that "kind of cheating". Learning it from play is the part I did not find done or measured.
- Maps drawn by the model itself were "a total loss" (LessWrong research notes, Apr 2025), matching our notes finding. So the harness keeps the map, not the model.
- Coordinates on the screenshot helped; models used a walk-to-coordinate tool only once they could tell which tile was which.
- Models plan poorly over long grids unaided, and execute-then-observe helps (PPNL, arXiv 2310.03249).
- A vision-only Fable 5 run with no aids took 1,785 turns and $65 to the Boulder Badge (one run, the author's own claims).

Sources are listed at the end.

## Ground rules

- All ground rules in `docs/IMPLEMENTATION_PLAN.md` apply: the gate, no ROM or key in the gate, never fake a live result, stop after each milestone for the human check.
- One commit per milestone, only after the operator has run its human check. Never push without asking.
- Every aid is a config switch, off by default, and appears in the `assistance` block of `run.json`, so `dunsparce runs --diff` shows it.
- Existing experiments and recorded runs must behave and replay exactly as before when the switches are off.
- The modularity rule below applies to every milestone. Every memory address goes in `games/pokemon_red/memory.py`, checked against pret's `pokered.sym`, with a `rom` test showing it change at a known point.
- Update `docs/DESIGN.md` §15 in the same commit as each interface change.
- Paid batches are the operator's to run. Build the experiment files and give the commands.

## Modularity rule (the operator's)

Everything specific to Pokémon Red lives under `games/pokemon_red/` and nowhere else, so a new game can be added without touching the rest. Routing and the learned map are generic and must work for any game that offers the contract below.

- **Red-specific, inside `games/pokemon_red/` only:** memory addresses, how a tile kind is computed, where the player sits on screen, what "free to walk" means, the start state and the scenario.
- **Generic, outside `games/`:** the navigation contract, press outcomes, closed-loop sequences, the `walk` action, the learned map, A* routing, map rendering, the coordinate overlay and all prompt text for these features.
- Generic code must not mention maps ids, tilesets, tiles of 16 pixels, a 10x9 screen, or any Pokémon term, in code or in prompt text.
- A game that does not offer the contract still runs. Turning a navigation switch on for such a game is an assembly error that names the missing capability, like the existing compatibility errors.
- Extend `tests/core/test_boundaries.py`: the new generic modules import nothing from `games/`, and no module outside `games/pokemon_red/` holds a memory address.
- The grid-world fake is the proof: every generic feature is tested against it, with no Pokémon code involved.

## Architecture (decided here, so the milestones fit together)

- **Navigation contract (generic, in `core/`).** An optional game capability, for example `Game.nav(emu) -> NavState | None`, for games played on a grid of discrete positions. `NavState` holds:
  - `area`: an opaque key for the current area;
  - `x`, `y`, `facing`, in the game's own grid coordinates;
  - `free`: true when a direction press would be a walking move (no text, menu, battle or scripted movement);
  - `cells`: the visible positions, each with its grid coordinates, an opaque kind key, and its rectangle on the screen in pixels. Empty when not `free`.
  - `moves`: which button moves in which grid direction.
  - Giving cells in grid coordinates with screen rectangles keeps all screen geometry inside the game.
- **Pokémon Red's implementation (in `games/pokemon_red/`).**
  - A walking tile is 2x2 of the 8x8 tiles in `wTileMap`, which holds the background without sprites or animation frames. Its kind is the tileset id plus those four tile ids, hashed to a short key. The kind is a re-encoding of the picture; no meaning is attached.
  - `area` is the map id. `free` can start from `_can_move` in `states.py`.
  - Addresses to add (symbol names from my memory; confirm each in `pokered.sym`): the current tileset (`wCurMapTileset`), the player's facing (`wSpritePlayerStateData1FacingDirection`), and whatever `free` needs (`wIsInBattle` is one candidate).
  - Geometry to confirm with a `rom` test: the player stands in column 4, row 4 of the 10x9 visible grid (counting from 0), so the cell at (c, r) is map tile (x + c - 4, y + r - 4).
- **Press outcomes (generic, action side).** `ControllerActions` takes the game's `nav` as an optional callable from assembly and records, per press: the button, and for move buttons pressed while `free`, whether the player moved, turned or was blocked, with the position before and after. The environment carries this report to the trace event and, when switched on, to the agent in a new optional `Observation` field.
- **Learned map (generic, agent side).** A new module (for example `agents/navmap.py`) fed only by `NavState` and the press outcomes. It belongs to the LLM agent, so `Agent.save` and `load` put it in checkpoints and resume works.
- **Routing (generic, agent side).** `move_to` is a tool the model sees; the agent turns it into a new controller action `walk(directions)` that is executed and recorded like any other. Replay then needs no map: it re-executes the recorded `walk`.
- **Offline testing.** Add a small grid-world fake game to `dunsparce/testing/` (walls, a one-way ledge, two areas joined by a door) that implements the contract, so the map and router are tested in the gate without a ROM.

## Milestones

### N1: A navigation-only scenario, with blocked moves measured

- Start state `pokemon_red/route1_start`: the player has a starter, has won or lost the rival battle, and stands outside Oak's lab.
  - Preferred: a scripted recipe from power-on, like `build_bedroom`; the rom tests already script the route to the starter.
  - If scripting the rival battle proves brittle, stop and ask: the fallback is a state saved from a recorded run with `dunsparce replay --to-step N --save-state`, which only the operator can make.
- Scenario `pokemon_red/viridian`: same goal text as `pokemon_red/brock`, success on entering Viridian City, default 200 steps.
- Add the navigation contract, Red's implementation of it, the grid-world fake, and the per-press record, written to the trace only. The agent sees nothing new.
- Run summary gains: blocked presses, repeats inside one action, repeats across decisions, distinct tiles visited. Definitions as in the report's method section.
- Experiment `experiments/red_viridian_haiku.toml`: screen only, as in the report's `notes-batch` (notes with the 10-turn reminder); since 29 Dec 2026 notes are off unless `--set agent.notes=true`.

Accept: gate passes; `uv run pytest -m rom` passes with tests for each new address and the grid geometry; a scripted run that walks into a wall twice reports 2 blocked, 1 repeat.

Human check: `uv run dunsparce state build pokemon_red/route1_start`, then the scripted run above shows the counts in its summary. Then the operator runs the baseline: `--trials 5 --label nav-baseline`.

### N2: Closed-loop button sequences

- Switch `actions.stop_on_blocked`: end a `press_buttons` sequence at the first direction press, made while `free`, that neither moved nor turned the player. Also end it when the area changes or `free` turns false.
- Switch `actions.report_presses`: the tool result the model gets for its last action lists what each press did and where the sequence stopped, in place of "Done. The screen below shows the result."
- Record both under `assistance.action_timing`. Design §3 item 3 already anticipates this as a game-provided interrupt.

Accept: on the grid-world fake, UP x4 into a wall after one free tile executes 2 presses and reports "moved, blocked, stopped"; A presses through text are never cut short; a run with both switches off has the same state hashes as before.

Human check: a stub-model run on Red with `--window` shows a sequence stopping at a wall. The operator runs `--label nav-closed-loop`.

### N3: Position as text

- A generic observation adapter `nav` whose part, marked `privileged`, carries the game's `NavState`. It requires the navigation capability.
- Switch `agent.navigation.position`: each turn's text gains one line, for example `Area 12, x=10, y=24, facing up.` The agent must not print the raw part.
- Tell the model in the prompt that x grows to the right and y grows downward, and that area numbers are arbitrary labels.

Accept: stub-model test shows the line; with the switch off the request is byte-identical to before.

Human check: the viewer shows the line on each step. The operator runs `--label nav-position`.

### N4: Coordinates on the screenshot

- Switch `observation.screen.grid`: draw thin grid lines and label x along the top edge and y along the left edge, so a position the model sees can be named by coordinate. The drawing is generic: it uses only the cell rectangles and coordinates in `NavState`. Only when `free`; text and battle screens stay unmarked.
- The image must stay legible at scale 3; check a sample by eye before the human check.

Accept: a rom test checks that the label over the player's column equals the player's x; a gate test does the same on the grid-world fake.

Human check: open a few `observations/` images (`frames/` is the raw screen). The operator runs `--label nav-grid`.

### N5: A map learned from play

- Per area, the map stores for each tile seen: its kind, whether the agent has stood on it, and for each direction of entry whether an attempt was blocked.
- Per kind and entry direction, it keeps two counts: entered and blocked. This is the similarity rule: exact match on kind. Looser similarity is not in this plan.
- Updating, each turn: first merge the visible kinds (only when `free`), then apply the press outcomes.
  - A move marks the entered tile as stood on. A jump of two tiles (a ledge) is still one successful entry.
  - A block marks that tile blocked from that direction.
  - Standing on a tile later always clears its blocked marks, so a person who was in the way does not block it for good.
- Exits: when a press changes the area, record the tile and direction left from, and the area and tile arrived at.
- Rendering (switch `agent.navigation.map`): a text window around the player, about 21 by 17 tiles, with x and y labels and a legend:
  - `@` you; `.` stood on; `#` blocked when tried;
  - `+` untried, but this kind of tile has only ever been enterable; `x` untried, but this kind has only ever blocked;
  - `?` untried and unknown or mixed; blank never seen; `>` a known exit.
  - Below it, list the known exits of this area with coordinates and where they led.
- Show the map in the newest turn only; when a turn becomes old, replace its map with a one-line stub. This avoids the token doubling the report found with notes.
- Record the feature and its thresholds under `assistance.memory`.

Accept, on the grid-world fake, in the gate: bumps and moves produce the expected symbols; after two bumps on one kind, an untried tile of that kind shows `x`; walking onto a once-blocked tile clears it; the door is listed as an exit after use; save then load gives an identical map; an interrupted and resumed run ends with the same map as an uninterrupted one.

Human check: the viewer shows the map growing over a stub-model run on Red. The operator runs `--label nav-map`.

### N6: Routing with `move_to`

- Controller action `walk(directions)`: direction buttons only, up to `actions.max_walk` (default 30), always closed-loop as in N2.
- Model-facing tool `move_to(x, y)` in the current area (switch `agent.navigation.move_to`). The agent runs A* on the learned map and emits one `walk`.
  - Step costs, as config defaults: stood on 1; `+` 2; `?` or never seen 5; `x` 25; an edge that blocked when tried is not used unless no other path exists.
  - A path longer than `max_walk` is cut; the result says so.
  - The tool result reports where the walk ended and why: arrived, blocked at a tile, area changed, or interrupted by text or a battle.
  - No path at all returns a message without acting, so the model can choose again in the same turn.
- The prompt tells the model to choose the destination itself, for example an exit, a `?` tile at the edge of the map, or a tile it sees on screen, and to use `press_buttons` for everything that is not walking.
- Record `move_to` under `assistance.actions` with level `macro`.

Accept, on the grid-world fake: `move_to` reaches a target around a wall; it routes down a ledge but never plans up it once that was blocked; an unexpected block stops the walk, updates the map, and a second `move_to` takes another way; replay of a run with `walk` actions verifies every hash.

Human check: a stub-model run with `--window` walks a multi-turn route. The operator runs `--label nav-route`.

### N7: The study and its report

- Six batches on `pokemon_red/viridian`, 5 trials each, 200 steps, each rung adding to the one before: baseline, closed loop, position, grid, map, routing.
- One more batch: the routing setup with notes on (`--set agent.notes=true`), to see whether notes still add anything to the map. (Notes were on in every rung until the operator made them off by default, 29 Dec 2026.)
- Then the best setup on `pokemon_red/brock` at 3,000 steps, twice.
- Measures: rate of reaching Viridian and the step; blocked and repeated presses; tiles of progress per decision; cost per decision; how often `move_to` is called and how its walks end.
- Write `docs/reports/<date>-navigation-study.md` in the style of the first report, with run and group ids.
- Expected spend: about $3 to $6 for the batches, $1 to $2.50 per Brock run.

## Known risks

- **`free` must be right.** A text box drawn over `wTileMap` would poison tile kinds, and a press swallowed by a script would count as a block. Test it at a sign, a menu, a battle start and Oak's scripted walk.
- **People in the way** look like blocked tiles. The plan relies on counts and on clearing by later success. If the study shows this misleads the router, reading sprite positions (which are visible on screen) is the fix; ask first.
- **Same picture, different behaviour** (doors, counters, water edges). Counts stay counts, and the router can still try an `x` tile at a high cost.
- **Coordinates at area borders.** Tiles of a neighbouring map are visible outdoors and get coordinates outside the current map, possibly negative. Use signed arithmetic and store them under the current area.

## Not in this plan

- Passability from game memory, pre-built maps, or tile meanings supplied by the harness.
- Maps drawn or edited by the model, and model-judged tile similarity.
- Routing across several areas in one call, and continuing a walk without a model decision.
- Fixing how notes are repeated in history (report, open problem 2), though N5's newest-turn-only mechanism could be reused for it later.

## Settled with the operator, or defaulted here

- Coordinates and area from game memory are allowed; collision is learned (operator, 28 Dec 2026).
- The area is shown as the map id number, not its name; the model may name areas in its notes. My default; the operator has not objected.
- The two Generation I reference files stay. I read them: they hold general controls knowledge (doors, ledges, grass) and a type chart, and no map or route content.
- The goal text stays: a human is told the objective too.

## Sources

- https://www.lesswrong.com/posts/Qk3kCb68NvKBayHZB/open-source-llm-pokemon-scaffold
- https://www.greaterwrong.com/posts/8aPyKyRrMAQatFSnG/
- https://www.lesswrong.com/posts/7mqp8uRnnPdbBzJZE/is-gemini-now-better-than-claude-at-pokemon
- https://rentry.co/gpp-about-20250612
- https://tamago1tech.github.io/pokemon-ai-play/index_en.html
- https://arxiv.org/pdf/2603.15563
- https://arxiv.org/html/2310.03249v3
- https://dev.to/qingze_hu_c4c251c1b353ede/i-replicated-the-vision-only-pokemon-run-anthropic-showcased-on-the-fable-5-launch-page-then-i-35ah
