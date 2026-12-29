# First Brock attempts: findings

29 Dec 2026. Fifteen attempts by Claude Haiku 5.5 on `pokemon_red/brock`, the scenario that
starts in Red's bedroom and succeeds on the Boulder Badge: five single runs while the
harness changed, then a study of whether the agent's notes help. The run directories are
gitignored; their ids are given so `dunsparce view` and `replay` can be run on them locally.

## Setup

Every run used the same start state (a new game, first controllable frame in the bedroom)
and stopped at 200 steps, or earlier by Ctrl-C. The agent saw only the screen, as a 480x432
screenshot per turn, and acted through two action tools: press up to 10 buttons in
sequence, or wait. It kept the last 20 turns of history, with screenshots on the most recent
ones, and had a short controls guide in its prompt, two Generation I reference files it could
read with a tool, and, except where noted, a notes tool.
Progress was judged from game memory by the evaluator, which the agent never sees.

## The single runs

Each run changed one thing, in response to what the previous run showed.

| Run | What changed | Starter at step | Furthest point | Cost | Per decision |
| --- | --- | --- | --- | --- | --- |
| 1 `20261228T232046Z-brock-llm-da1a` | as built in M7 | 99 | rival battle (stopped at 189) | $0.084 | $0.00044 |
| 2 `20261229T000025Z-brock-llm-4bad` | settle before each screenshot; FAST text | 61 | Route 1, lost near the ledges | $0.071 | $0.00036 |
| 3 `20261229T005417Z-brock-llm-f749` | notes in goal, plan and world, with a reminder | 57 | **Viridian City at step 180** | $0.157 | $0.00078 |
| 4 `20261229T013652Z-brock-llm-9904` | `route` notes asking for blocked spots | 80 | **Viridian City at step 197** | $0.170 | $0.00085 |
| 5 `20261229T015643Z-brock-llm-2528` | notes off | 50 | halfway up Route 1 | $0.076 | $0.00038 |

## What each run showed

1. **Screenshots were taken mid-animation** (run 1). Each was taken 16 frames after the last
   button press, while text was still typing, a door was fading or a scripted walk was under
   way. The agent pressed A at text it could not yet read and misread scenes: during Oak's
   walk into the lab it believed it was in Pallet Town. *Changed for run 2:* after each
   action the game runs, with no input, until the screen stops producing new pictures
   (`settle_quiet_frames`), and the bedroom state sets text speed FAST and battle
   animations OFF. Run 2's thoughts matched the screen throughout.
2. **Text cost one decision per box** (run 2: 133 of 200 decisions were a single A press).
   Once it could read the text, the agent advanced it one box at a time. Run 3 halved this
   (66) with no change aimed at it; its notes included a battle routine ("FIGHT then SCRATCH;
   press A to advance text"), which may be why.
3. **The agent kept no memory of the world** (run 2: it never updated its one free-text
   scratchpad). It wandered among the Route 1 ledges repeating failed moves. *Changed for
   run 3:* notes in three sections, `goal`, `plan` and `world`, with rules in the prompt for
   when to update each and a reminder after 10 turns without an update. Run 3 wrote 7
   updates and crossed Route 1. Whether the notes caused that is what the study below tests.
4. **Asking for obstacles in the notes did not work** (run 4). Its `route` section was asked
   to record every spot where a move did not move it; in 5 updates it recorded none, writing
   progress summaries instead. Replaying runs 3 and 4 press by press showed why notes could
   not have fixed the repeated moves anyway: about two thirds of them happen *inside a single
   action*, such as UP x4 into a tree, where every press after the first lands without the
   agent seeing the result. Repeats across decisions, the ones memory could prevent, were
   10 in each run.
5. **Without notes the agent did not reach Viridian** (run 5), though it reached the starter
   fastest. One run each cannot separate the effect of notes from luck, so the study ran
   both setups as batches.

## Do notes help? A study

**Method.** The same scenario, start state and 200-step limit, run as batches with
`--trials 5`: notes off (`agent.notes = false`, label `no-notes`, group-d0272183) and notes
with a reminder after 10 turns (label `notes-batch`, group-abb8d004, commit f61e7a7). The
no-notes group also includes run 5, which used the same setup, so 6 runs. Blocked moves were
counted by replaying each run press by press against its recorded state hashes; all replays
verified. A blocked press is a direction pressed outside text and battle that neither moved
nor turned the player; it "repeats" if the same tile and direction were blocked before,
either in the same action or in an earlier decision.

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
notes it never turned back and got further up Route 1. They do not reduce repeated mistakes:
repeats were higher with notes, partly because those runs covered more ground, and the agent
almost never writes obstacles down. The evidence is modest: 2/5 against 0/6 would arise by
chance about 18% of the time if notes did nothing (one-sided Fisher exact test). Adding runs 3
and 4, both of which reached Viridian with notes, gives about 5%, but they were single runs
and run 4 used different sections, so that figure is optimistic. The costs are clear: notes
more than double the cost per decision, and with notes about a third of steps carry no
stated thought.

Runs vary widely even with identical setups: the starter came anywhere from step 43 to 119.
One no-notes run never got it at all: it entered Oak's lab before Oak had stopped it at the
edge of town, so the event that hands out starters never fired, and it spent its 200 steps
between the lab, the town and the house.

## Open problems, in order of importance

1. **Blind action sequences.** About two thirds to three quarters of repeated blocked moves
   happen inside a single action, because presses after the first run without the agent
   seeing their effect.
2. **Notes are copied into every turn of the history**, which more than doubles input tokens
   (7.5k to about 20k per decision). Only the newest turn needs them.
3. **With notes, about a third of steps have no stated thought**, so those steps cannot be
   explained afterwards.
4. **The agent updates its notes almost only when reminded** (1 to 2 unprompted updates per
   200 steps), and its notes go stale: run 3 planned "stuck on Route 1" 18 steps after
   reaching Viridian City, and replacing `world` erased what it knew of Pallet Town.
5. **Malformed tool arguments** in every run: `wait` with `frames: "[60]"`, and actions of 11
   to 16 buttons where at most 10 are allowed. Claude's strict tool mode should stop the
   first.
6. **Text-heavy stretches are still slow**: Oak's lab took 50 to 120 steps, much of it in the
   rival battle.
7. **Game settings are chosen for the agent.** FAST text and animations OFF are built into
   the start state rather than chosen by the agent, and are not yet in the assistance block.

## Ideas considered and not pursued

- Telling the agent whether its last action changed the screen: this does perception for
  it, and should be recorded as assistance if it is ever tried.
- A log of failed attempts keyed by screen hash: screens rarely repeat exactly outdoors
  (NPCs, animations, facing), so it would seldom match where it matters.
- Letting the game run while the model thinks: it would make results depend on inference
  speed and break exact replay.

## Conclusions

- **The harness supports this kind of study.** Every one of the 15 runs replayed exactly
  from its trace, a 200-step run costs 7 to 17 cents, and the trace, viewer and replay were
  enough to find each problem above. Because identical setups vary so much, comparisons
  need batches of runs, not single runs.
- **Seeing the screen at the right moment mattered most.** Settling before each screenshot
  was the largest single improvement: it turned misreadings into accurate readings and cut
  the time to the starter from step 99 to about 60.
- **Haiku 5.5 can play the opening when it can see clearly.** It chose a starter, won the
  rival battle and wild battles, and in its best runs reached Viridian City near the end of
  200 steps. Navigation, not battle or text, is now the bottleneck.
- **Self-written notes are a weak and costly memory as built.** They seem to help the agent
  keep its direction, but not avoid repeated mistakes; the agent writes them mostly when
  prompted, lets them go stale, and they double the cost.
- **The next lever is the action interface, not more memory prompts.** Most repeated
  mistakes come from blind multi-press actions, which no amount of note-taking can prevent.
- **Cost is not what stands between the agent and Brock.** At $0.0004 to $0.0008 per
  decision, a 3000-step attempt costs $1 to $2.50, well inside a $10 to $20 budget. What
  limits it is how efficiently the agent navigates.
