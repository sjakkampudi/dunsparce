# First Brock attempts: findings

29 Dec 2026. Three attempts by Claude Haiku 5.5 on `pokemon_red/brock` from the bedroom,
each stopped by the operator or at 200 steps. The run directories are gitignored; their ids
are given so `dunsparce view` and `replay` can be run on them locally.

## Results

- **Run 1** (`20261228T232046Z-brock-llm-da1a`), as built in M7: 189 steps, Ctrl-C,
  $0.084. Starter at step 99; ended in the rival battle in Oak's lab.
- **Run 2** (`20261229T000025Z-brock-llm-4bad`), with settling and FAST text: 200 steps,
  $0.071. Starter at step 61; reached Route 1 at step 129 and got lost near its ledges.
- **Run 3** (`20261229T005417Z-brock-llm-f749`), with notes in three sections and a reminder
  after 10 turns: 200 steps, $0.157. Starter at step 57; **reached Viridian City at step 180**.

Cost per decision: $0.00044, $0.00036, $0.00078. Time per decision: 2.4 s, 3.1 s, 3.9 s.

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

## Open problems, in order of importance

1. **Notes are copied into every turn of the history**, which doubled input tokens (7.5k to
   about 20k per decision). Only the newest turn needs them. Dropping them from older turns
   in blocks, as screenshots already are, would keep the prompt prefix stable for caching.
2. **The agent updates its notes only when reminded.** All 7 updates came on reminded turns;
   it ignored the turn-1 instruction and 48 consecutive reminders before the first.
3. **Notes go stale and lose facts.** At step 198 it planned "stuck on Route 1" while it had
   been in Viridian City for 18 steps, and replacing `world` erased what it knew of Pallet
   Town.
4. **Silent steps rose to 83 of 200** in run 3 (18 in run 2), concentrated in dialogue and
   battle. Harmless for play, but those steps cannot be explained afterwards.
5. **Malformed tool arguments**: `wait` with `frames: "[60]"` in every run (2 to 5 times),
   and once 16 buttons where at most 10 are allowed. Claude's strict tool mode should stop
   the first.
6. **Text-heavy stretches are still slow**: Oak's lab took 86 to 97 steps in every run, about
   55 to 60 of them in the rival battle.
7. **Game settings are chosen for the agent.** FAST text and animations OFF are built into
   the start state rather than chosen by the agent, and are not yet in the assistance block.

## Rejected ideas

- Telling the agent whether its last action changed the screen: this does perception for
  it, and it should be recorded as assistance if it is ever tried.
- A log of failed attempts keyed by screen hash: screens rarely repeat exactly outdoors
  (NPCs, animations, facing), so it would seldom match where it matters.
- Letting the game run while the model thinks: it would make results depend on inference
  speed and break exact replay.
