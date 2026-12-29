# First Brock attempts: findings

29 Dec 2026. Attempts by Claude Haiku 5.5 on `pokemon_red/brock` from the bedroom, each
stopped by the operator or at 200 steps: five single runs while the harness changed, then a
study of whether notes help (15 runs in all). The run directories are gitignored; their ids
are given so `dunsparce view` and `replay` can be run on them locally.

## Results

- **Run 1** (`20261228T232046Z-brock-llm-da1a`), as built in M7: 189 steps, Ctrl-C,
  $0.084. Starter at step 99; ended in the rival battle in Oak's lab.
- **Run 2** (`20261229T000025Z-brock-llm-4bad`), with settling and FAST text: 200 steps,
  $0.071. Starter at step 61; reached Route 1 at step 129 and got lost near its ledges.
- **Run 3** (`20261229T005417Z-brock-llm-f749`), with notes in three sections and a reminder
  after 10 turns: 200 steps, $0.157. Starter at step 57; **reached Viridian City at step 180**.
- **Run 4** (`20261229T013652Z-brock-llm-9904`), with a `route` section asking for the path
  and every blocked spot (`experiments/red_brock_haiku_route.toml`): 200 steps, $0.170.
  Starter at step 80; Viridian City at step 197.
- **Run 5** (`20261229T015643Z-brock-llm-2528`), with notes off: 200 steps, $0.076.
  Starter at step 50; stalled halfway up Route 1.

Cost per decision: $0.00044, $0.00036, $0.00078, $0.00085, $0.00038.

## What we found and what changed

1. **Screenshots were taken mid-animation** (run 1). Each was taken 16 frames after the last
   button press, while text was still typing, a door was fading or a scripted walk was under
   way. The agent pressed A at text it could not yet read and misread scenes: during Oak's
   walk into the lab it believed it was in Pallet Town. *Changed:* after each action the
   game now runs until the screen stops producing new pictures (`settle_quiet_frames`), and
   the bedroom state sets text speed FAST and battle animations OFF. Run 2's thoughts
   matched the screen throughout.
2. **One A press per decision** (run 2: 133 of 200 decisions). With readable text, the
   agent advanced one box per decision. Run 3 halved this (66) without a direct change,
   apparently because its own notes said how to get through battles.
3. **No memory of the world** (run 2: zero notes updates in 200 steps). It wandered among
   the Route 1 ledges repeating failed moves. *Changed:* notes are now `goal`, `plan` and
   `world`, with rules in the prompt for when to update each and a configurable reminder.
   Run 3 wrote 7 updates and crossed Route 1.

## Do notes help? A study

**Method.** The same scenario, start state and 200-step limit, run as batches with
`--trials 5`: notes off (`agent.notes = false`, label `no-notes`, group-d0272183) and notes
with a reminder after 10 turns (label `notes-batch`, group-abb8d004, commit f61e7a7). The
no-notes group also includes run 5, so 6 runs. Blocked moves were counted by replaying each
run press by press against its recorded state hashes; all replays verified. A blocked press
is a direction pressed outside text and battle that neither moved nor turned the player; it
"repeats" if the same tile and direction were blocked before, either in the same action or
in an earlier decision.

**Results** (medians where not stated):

| | Notes with reminder (5) | No notes (6) |
| --- | --- | --- |
| Reached Viridian City | 2/5 (steps 191, 189) | 0/6 |
| Starter at step | 62 | 55 |
| Furthest north on Route 1 (y; 0 is Viridian) | 14 | 24 |
| Turned back from Route 1 to Pallet Town | 0 | 2 |
| Repeated blocks within an action / across decisions | 32 / 9 | 17 / 6.5 |
| Notes updates per run (unprompted) | 7 to 10 (1 to 2) | none |
| Steps with no stated thought | 68 | 0.5 |
| Cost per decision | $0.00083 | $0.00038 |

**Reading.** Notes probably help a little, by keeping the agent pointed at its goal: with
notes it never turned back and got further up Route 1. They do not reduce repeated mistakes,
and the agent almost never writes obstacles down even when asked to (run 4). The evidence is
modest: 2/5 against 0/6 would arise by chance about 18% of the time if notes did nothing
(one-sided Fisher exact test); adding runs 3 and 4, both of which reached Viridian with
notes, gives about 5%, but those were single runs and run 4 used different sections. The
costs are clear: notes more than double the cost per decision, and with notes about a third
of steps carry no stated thought.

One no-notes run never got the starter: it entered Oak's lab before Oak had stopped it at the
edge of town, so the event that hands out starters never fired, and it spent its 200 steps
between the lab, the town and the house.

## Open problems, in order of importance

1. **Blind action sequences.** Most repeated blocked moves (about two thirds) happen inside
   a single action, such as UP x4 into a tree, because presses after the first run without
   the agent seeing their effect. Notes cannot fix this.
2. **Notes are copied into every turn of the history**, which more than doubles input tokens
   (7.5k to about 20k per decision). Only the newest turn needs them.
3. **With notes, about a third of steps have no stated thought** (median 68 of 200, against
   0.5 without notes), so those steps cannot be explained afterwards.
4. **The agent updates its notes almost only when reminded** (1 to 2 unprompted updates per
   200 steps), and its notes go stale: run 3 planned "stuck on Route 1" 18 steps after
   reaching Viridian City, and replacing `world` erased what it knew of Pallet Town.
5. **Malformed tool arguments** in every run: `wait` with `frames: "[60]"`, and actions of 11
   to 16 buttons where at most 10 are allowed. Claude's strict tool mode should stop
   the first.
6. **Text-heavy stretches are still slow**: Oak's lab took 50 to 120 steps, much of it in
   the rival battle. Progress also varies widely between identical runs (starter anywhere
   from step 43 to 119, or never), so any comparison needs several runs per setup.
7. **Game settings are chosen for the agent.** FAST text and animations OFF are built into
   the start state rather than chosen by the agent, and are not yet in the assistance block.

## Rejected or tried ideas

- A `route` notes section asking for every blocked spot (run 4): the agent never recorded
  one; its route updates were progress summaries.
- Telling the agent whether its last action changed the screen: this does perception for
  it, and it should be recorded as assistance if it is ever tried.
- A log of failed attempts keyed by screen hash: screens rarely repeat exactly outdoors
  (NPCs, animations, facing), so it would seldom match where it matters.
- Letting the game run while the model thinks: it would make results depend on inference
  speed and break exact replay.
