# Navigation aids on the way to Brock: findings

29 to 30 Dec 2026. A study of the navigation aids from `docs/NAVIGATION_PLAN.md` (N1 to N6),
run as milestone N7. Claude Haiku 5.5 plays `pokemon_red/brock` with one more aid switched
on in each batch. The run directories are gitignored; their ids are given so
`dunsparce view` and `replay` can be run on them locally. Five batches of five runs were
run, 25 runs in all, for $2.96. A sixth batch, R5 with notes on, was planned and not run
(see below). No code was changed during the study.

## Setup

The setup mirrors the notes study in `2026-12-29-first-brock-attempts.md`. Every run starts
in the bedroom from the same state, stops at 200 steps, sees a 480x432 screenshot each turn,
keeps 20 turns of history, has the controls guide pinned and the two Generation I references
in a catalog. Notes are off, the default since commit f660cd8. Each batch is `--trials 5` of
`experiments/red_brock_haiku.toml` with `--set limits.steps=200 --set limits.spend_usd=1`,
plus the aids below. Every aid adds to the ones before it:

| Batch | Label | Adds |
| --- | --- | --- |
| R1 | `brock200-closed-loop` | an action stops at the first blocked press; each press is reported back |
| R2 | `brock200-position` | area and coordinates as text |
| R3 | `brock200-grid` | coordinate grid drawn on the screenshot |
| R4 | `brock200-map` | a map learned from the agent's own moves |
| R5 | `brock200-route` | a `move_to(x, y)` tool that routes over that map |
| R5n | `brock200-route-notes` | R5 with notes on |

**The baseline** is the notes study's no-notes group (group-d0272183, 6 runs): the same
scenario, limits and inputs with every aid off. With all aids off, the requests are the same
byte for byte as they were then, which a test checks. Those run directories are no longer on
disk, so the baseline's figures are taken from the earlier report rather than recomputed.

**Measures.** Progress is judged from game memory by the evaluator, which the agent never
sees. A press is *blocked* if it was a direction pressed outside text and battle that neither
moved nor turned the player. It *repeats* if the same tile and direction were blocked before,
in the same action or in an earlier decision. From R1 on, the runs record every press and its
outcome, so blocks are counted from the trace; the baseline counted them by replay. The
figures are computed by a short script over `events.jsonl`, not part of the repository.

*Correction, found in R5:* a press the harness records as "turned" (the facing changed but
the player did not move) is in practice a block too. Of 228 times a direction was pressed
again right after a "turned" press, 227 were blocked. The per-batch tables keep the original
definition, so they can be compared with the baseline, which used it too; the section
"Turns are blocks" at the end recounts every batch with turns included.

## R1: stop at the first blocked press

Runs (group-a7b27f89, commit f660cd8):

| Run | Starter at step | Route 1 at step | Furthest north (y) | Viridian at step | Blocked | Repeats across decisions | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `20261229T213408Z-brock-llm-0649` | 66 | 135 | 24 | - | 18 | 0 | $0.072 |
| `20261229T213805Z-brock-llm-c10f` | 51 | 117 | 24 | - | 22 | 4 | $0.076 |
| `20261229T214240Z-brock-llm-7eb5` | 54 | never | - | - | 52 | 20 | $0.100 |
| `20261229T214935Z-brock-llm-5041` | 44 | 89 | 0 | **190** | 22 | 3 | $0.075 |
| `20261229T215343Z-brock-llm-a6c1` | 66 | 184 | 34 | - | 19 | 4 | $0.073 |

Against the baseline (medians where not stated):

| | Baseline, no aids (6) | R1 (5) |
| --- | --- | --- |
| Reached Viridian City | 0/6 | 1/5 (step 190) |
| Starter at step | 55 | 54 |
| Furthest north on Route 1 (y; 0 is Viridian) | 24 | 24 |
| Turned back from Route 1 to Pallet Town | 2 runs | 0 |
| Repeated blocks within an action / across decisions | 17 / 6.5 | 0 / 4 |
| Cost per decision | $0.00038 | $0.00038 |

**What R1 showed.**

1. **Repeats inside an action fell, but did not disappear.** An action now ends at its
   first blocked press. By the original definition no repeat inside an action is left, but
   the definition misses walls hit while changing direction ("DOWN turned, DOWN blocked"),
   which do not stop the action. Counting those, a median of 7 repeats inside an action
   remain (see "Turns are blocks"). Repeats across decisions fell a little (6.5 to 4), but one
   run had 20 of them.
2. **The agent reads the report about half the time.** After an action that stopped, its
   next thought mentions the block (a wall, "blocked", "in the way") in 53 of 125 cases. The
   rest of the time it replans from the screenshot as if the action had run.
3. **Getting lost now looks different: confusion about which way things are.** Run 7eb5
   never left Pallet Town. After the starter it took Oak's lab for the Pewter City Gym and
   spent steps 128 to 170 going back and forth below it, between (9, 11), (9, 13) and
   (15, 12). Each time the screen scrolled it decided the door had moved: "the door is now
   to the left", then "now about four tiles to the right". Every block was reported to it,
   but a report says what happened, not where it is. This is what position text (R2) and the
   grid (R3) are meant to fix.
4. **Most of the 200 steps are not spent walking.** Only 40 to 62 decisions per run were in
   the overworld (100 in the lost run); 132 to 155 went to text, menus and battles, mostly
   one A press each. The runs that reached Route 1 did so at steps 89 to 184, which leaves 16
   to 111 steps to cross it. The navigation aids can only act on that part, so at 200 steps
   their effect on whether a run reaches Viridian will be small and noisy. The time from
   entering Route 1 to the furthest point, and blocks per overworld decision, will be better
   measures of the aids than milestones alone.
5. **Malformed actions are unchanged:** 5 or 6 a run, all sequences of 11 to 14 buttons, or
   `wait` with a list for `frames`.

**Reading.** Stopping at the first block helps and costs nothing: the cost per decision is
the same. It would help more if it also stopped at a turn into a wall. 1/5 reaching
Viridian against 0/6 is well within chance. The agent's
main problem has moved from pressing blindly into walls to not knowing where it is.

## R2: position as text

Each turn now carries a line such as "Area 0, x=5, y=8, facing down.", and the prompt says x
grows to the right, y grows downward, and area numbers say nothing about where areas lie.
Runs (group-69ccb7e8, commit f660cd8):

| Run | Starter at step | Route 1 at step | Furthest north (y) | Viridian at step | Blocked | Repeats across decisions | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `20261229T223325Z-brock-llm-739e` | 98 | 168 | 24 | - | 20 | 0 | $0.088 |
| `20261229T223847Z-brock-llm-f6c0` | 128 | never | - | - | 42 | 10 | $0.101 |
| `20261229T224531Z-brock-llm-46a7` | 56 | 138 | 0 | **158** | 30 | 5 | $0.094 |
| `20261229T225200Z-brock-llm-eb87` | never | never | - | - | 64 | 20 | $0.133 |
| `20261229T230228Z-brock-llm-f41c` | 102 | 178 | 28 | - | 27 | 3 | $0.090 |

| | Baseline (6) | R1 (5) | R2 (5) |
| --- | --- | --- | --- |
| Reached Viridian City | 0/6 | 1/5 (190) | 1/5 (158) |
| Reached Route 1 | not recorded | 4/5 | 3/5 |
| Starter at step | 55 | 54 | 100 (one run never) |
| Furthest north on Route 1 (y) | 24 | 24 | 24 |
| Turned back from Route 1 | 2 runs | 0 | 0 |
| Repeated blocks within an action / across decisions | 17 / 6.5 | 0 / 4 | 0 / 5 |
| Cost per decision | $0.00038 | $0.00038 | $0.00047 |

**What R2 showed.**

1. **The batch lost most of its time in Pallet Town, before the starter.** The starter is
   handed out only after Oak stops the player at the north edge of town and walks them to
   his lab. Every R1 run reached that edge by step 24. In R2, only one run did; the others
   reached it at steps 44, 59 and 92, or never (run eb87). Until then they searched Pallet
   Town for "the Pewter City Gym": they named Pewter or a gym in 4, 17, 48 and 10 of their
   thoughts before the starter, against 0 to 3 in each R1 run. They went into Oak's lab
   before Oak had brought them there (1, 6, 13 and 2 times) and took it for the Gym. Run eb87
   entered the lab 13 times and never got a Pokémon. One R1 run (7eb5) made the same mistake,
   but only after getting its starter.
2. **Nothing in the position aid explains this.** The prompt text is neutral, and the
   first thoughts outside the house are the same in both batches ("I'll head down and look
   around"). With 5 runs a batch, 4 late runs against none would arise by chance about 2% of
   the time (one-sided Fisher exact test), so it is probably not luck alone. One possible
   cause is that coordinates change how the agent plans: in the lost runs it set itself
   targets such as "the door at (12, 11)" and kept walking between them. R3 to R5 all keep
   the position line, so they will show whether this repeats.
3. **On Route 1 the position helped little that can be measured.** Run 46a7 crossed Route 1
   in 20 steps (138 to 158), the fastest crossing so far; R1's one crossing took 101. But it
   met no wild Pokémon and its thoughts plan by sight ("the gap in the bushes"), mostly
   mentioning coordinates only to say where it is. The two runs that entered Route 1 late
   got no further than R1's runs did.
4. **Coordinates did not fix the scroll confusion.** In run eb87 the agent still wrote "the
   door is now to my left" and then "about six tiles east of me" about the same door, with
   its position in front of it. Knowing its own x and y does not tell it the x and y of what
   it sees. The grid in R3 labels the screen with coordinates.
5. **It costs about 25% more per decision** ($0.00047 against $0.00038). The prompt is only
   100 tokens longer; most of the increase comes from longer thoughts and the runs that got
   lost. The agent mentions the block in its next thought after 73 of 187 stopped actions
   (39%, against 42% in R1).

**Reading.** The position line did not help, and this batch did worse than R1 because most
runs lost 20 to 70 steps in Pallet Town looking for Brock's Gym. Whether that comes from the
aid or from chance will be clearer after R3, which keeps the line.

## R3: the grid on the screenshot

The screenshot now has a translucent grid with the x of each column along the top and the
y of each row down the side, in the same coordinates as the position line. It is drawn only
while the player can walk, not over text, menus or battles. Runs (group-31ca7c4e,
commit f660cd8):

| Run | Starter at step | Route 1 at step | Furthest north (y) | Viridian at step | Blocked | Repeats across decisions | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `20261229T231017Z-brock-llm-b089` | 64 | 137 | 18 | - | 8 | 0 | $0.074 |
| `20261229T231359Z-brock-llm-5f91` | 53 | 118 | 0 | **182** | 15 | 0 | $0.084 |
| `20261229T231838Z-brock-llm-9960` | 84 | 156 | 14 | - | 20 | 3 | $0.094 |
| `20261229T232427Z-brock-llm-d0ff` | 32 | 75 | 14 | - | 19 | 2 | $0.100 |
| `20261229T233119Z-brock-llm-3446` | 69 | 134 | 14 | - | 16 | 1 | $0.094 |

| | Baseline (6) | R1 (5) | R2 (5) | R3 (5) |
| --- | --- | --- | --- | --- |
| Reached Viridian City | 0/6 | 1/5 (190) | 1/5 (158) | 1/5 (182) |
| Reached Route 1 | not recorded | 4/5 | 3/5 | **5/5** |
| Starter at step | 55 | 54 | 100 (one never) | 64 |
| Furthest north on Route 1 (y) | 24 | 24 | 24 | **14** |
| Turned back from Route 1 | 2 runs | 0 | 0 | 0 |
| Blocked presses | not comparable | 22 | 30 | **16** |
| Repeated blocks within an action / across decisions | 17 / 6.5 | 0 / 4 | 0 / 5 | 0 / **1** |
| Cost per decision | $0.00038 | $0.00038 | $0.00047 | $0.00047 |

**What R3 showed.**

1. **The grid is the first aid that clearly moves the agent further.** Every run reached
   Route 1. Of the four that did not reach Viridian, three got to y = 14 and one to y = 18,
   where no R1 or R2 run that stayed on Route 1 got past y = 24. That is past the ledge band
   where earlier runs, the baseline included, spent most of their Route 1 time.
2. **The agent now plans in coordinates of what it sees, not just of itself.** Thoughts
   such as "the tree line on row 23 runs from x = 12 to x = 17", "a fence column at x = 18
   blocks the east side" and "the gap at (9, 18)" are the norm: 53 to 65 thoughts per run
   name a row, column or cell in the four runs that got furthest. The R2 scroll confusion,
   where a door seemed to move each time the screen scrolled, did not recur.
3. **Fewer blocks, and almost no repeats.** The median run had 16 blocked presses (R1 22,
   R2 30) and 1 repeat across decisions (R1 4, R2 5). The agent reads a wall's position off
   the grid and plans around it rather than walking into it.
4. **The Pallet Town detour mostly went away.** Three runs reached Oak's trigger by step 15;
   two took until 37 and 42. They named Pewter or a gym in 1 to 6 thoughts before the
   starter and went into the lab early at most once. At this point R2's 20 to 70 lost steps
   looked like bad luck; R4 showed otherwise (see below).
5. **The next limit is memory of what was tried.** Run d0ff reached Route 1 at step 75, the
   earliest of any run, and still ended at y = 14. From step 117 to 200 it tested row 13 one
   cell at a time ("the boulder at (12, 13) blocks the way north… I'll step east to (13, 14)
   and try"), went south around a ledge, came back, and tested the same cells again. Only 2
   presses repeated exactly, because it kept trying neighbouring cells, but it covered the
   same ground twice. This is the gap R4's learned map is meant to fill.
6. **More steps with no stated thought:** 48 in run b089 and 28 in d0ff, against at most 9
   in any R1 or R2 run. They are mostly single A presses through text, so little is lost,
   but the cause is not yet known.
7. **Same cost per decision as R2** ($0.00047), so the grid image costs nothing extra; the
   increase over R1 comes with the position line. The agent mentions the block after 31 of
   68 stopped actions (46%), and has fewer of them to mention.

**Reading.** Labelling the screen with coordinates helps where position text alone did not:
the agent can name and avoid the walls it sees, and it gets about 10 rows further up Route 1.
1/5 reaching Viridian is unchanged, which at 200 steps mostly reflects how many steps are
left after the lab and the first battles.

## R4: the learned map

Each turn now also carries a text map of the current area, built only from the agent's own
moves: cells it has stood on, cells that blocked it, exits it has used, and a guess (`+`, `x`
or `?`) for untried cells from how cells that look the same behaved. Only the newest turn
has the map. Runs (group-e48be934, commit f660cd8):

| Run | Starter at step | Route 1 at step | Furthest north (y) | Viridian at step | Blocked | Repeats across decisions | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `20261230T002329Z-brock-llm-345d` | 69 | 132 | 0 | **171** | 22 | 0 | $0.141 |
| `20261230T002929Z-brock-llm-4f25` | 143 | never | - | - | 26 | 2 | $0.169 |
| `20261230T003831Z-brock-llm-f674` | 74 | 156 | 24 | - | 18 | 0 | $0.156 |
| `20261230T004410Z-brock-llm-116c` | 121 | 195 | 28 | - | 25 | 2 | $0.164 |
| `20261230T005151Z-brock-llm-3ec5` | never | never | - | - | 75 | 8 | $0.183 |

| | Baseline (6) | R1 (5) | R2 (5) | R3 (5) | R4 (5) |
| --- | --- | --- | --- | --- | --- |
| Reached Viridian City | 0/6 | 1/5 (190) | 1/5 (158) | 1/5 (182) | 1/5 (171) |
| Reached Route 1 | not recorded | 4/5 | 3/5 | 5/5 | 3/5 |
| Starter at step | 55 | 54 | 100 (one never) | 64 | 98 (one never) |
| Furthest north on Route 1 (y) | 24 | 24 | 24 | 14 | 24 |
| Turned back from Route 1 | 2 runs | 0 | 0 | 0 | 1 |
| Blocked presses | not comparable | 22 | 30 | 16 | 25 |
| Repeated blocks within an action / across decisions | 17 / 6.5 | 0 / 4 | 0 / 5 | 0 / 1 | 0 / 2 |
| Cost per decision | $0.00038 | $0.00038 | $0.00047 | $0.00047 | $0.00082 |

**What R4 showed.**

1. **The map makes the agent explore, and indoors that is costly.** It reads untried cells
   as leads: "the tile at (2, 0) is still unexplored, so I'll step left and try going up
   there", "the untried '+' cells along column 9 are the best remaining leads". Run 3ec5
   wrote 76 thoughts like this and spent 128 of its 200 steps probing the walls of the two
   houses cell by cell, looking for a second exit; it never got a Pokémon. Run 116c wrote 23
   and spent 45 steps in the houses. No run in R1 to R3 wrote more than 2 such thoughts or
   spent more than 28 steps in the houses. The map shows every untested wall cell as an open
   question, and nothing in it says that a room usually has one door.
2. **The Pallet Town detour came back, and with it the position line looks to blame.** Two
   runs reached Oak's trigger only at steps 80 and 111, and one never did, while they
   searched for "the Gym" (23, 39 and 42 thoughts naming Pewter or a gym before the starter).
   Counting runs that reached the trigger after step 30: R1 0/5; R2 4/5, R3 2/5, R4 3/5. All
   three batches with the position line, 9/15, against none of 5 without it: about 3% by
   chance (one-sided Fisher exact test). A likely mechanism: "Area 0" replaces the sense of
   being in the home town, and the goal's "Pewter City" fills the gap. Several thoughts
   say outright "I'm outside at (12, 12) in Pewter City" when standing in Pallet Town.
3. **On Route 1 the map is used well when the agent gets there.** Run 345d crossed it in 39
   steps, picking untried cells from the map and getting past the boulder row at y = 13 in
   five decisions, where R3's run d0ff spent 80 steps. Run f674 used the map to follow open
   columns south ("the map shows an open column at x = 8 running down to row 28") and walked
   back into Pallet Town, the batch's one turn back. The map records how to get somewhere,
   not which way is forward.
4. **Repeats stayed low but did not fall further:** a median of 2 across decisions, against
   R3's 1. The agent's next thought mentions the block after 69 of 116 stopped actions
   (59%, the highest so far), because the map now shows it.
5. **It costs 75% more per decision than R3** ($0.00082 against $0.00047; $0.81 for the
   batch). Input grows by about 1,000 to 2,500 tokens a decision for the map, and output by
   more: median output per decision rose from about 100 tokens to 105 to 715, longest in the
   runs that explored most.

**Reading.** The map works as a memory on Route 1, but it also changes what the agent wants
to do: it turns untried cells into goals. In rooms and towns, where most cells are walls
nobody needs to test, that cost two of five runs most of their steps. Together with the
position line's effect on the opening, R4 did worse than R3. R5 adds `move_to` on top of the
same map, so it will show whether routing turns the map's knowledge into faster progress, or
the exploration habit continues.

## R5: `move_to`

The agent can now call `move_to(x, y)`. It routes over the learned map to a cell in the
current area and walks the route, stopping at the first block, at an area change, or when
text appears. Routes go through untried cells where needed, weighted by the map's guesses.
Plain `press_buttons` is still available. Runs (group-144ae7f4, commit f660cd8):

| Run | Starter at step | Route 1 at step | Furthest north (y) | Viridian at step | Blocked | Repeats across decisions | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `20261230T011426Z-brock-llm-4cf2` | never | never | - | - | 66 | 30 | $0.171 |
| `20261230T012342Z-brock-llm-915e` | 155 | never | - | - | 9 | 0 | $0.153 |
| `20261230T013020Z-brock-llm-3d60` | 150 | never | - | - | 8 | 0 | $0.155 |
| `20261230T013712Z-brock-llm-fbf8` | 69 | 194 | 28 | - | 12 | 0 | $0.151 |
| `20261230T014336Z-brock-llm-7f23` | 138 | never | - | - | 18 | 4 | $0.171 |

| | Baseline (6) | R1 (5) | R2 (5) | R3 (5) | R4 (5) | R5 (5) |
| --- | --- | --- | --- | --- | --- | --- |
| Reached Viridian City | 0/6 | 1/5 | 1/5 | 1/5 | 1/5 | **0/5** |
| Reached Route 1 | not recorded | 4/5 | 3/5 | 5/5 | 3/5 | **1/5** |
| Starter at step | 55 | 54 | 100 (one never) | 64 | 98 (one never) | 144 (one never) |
| Furthest north on Route 1 (y) | 24 | 24 | 24 | 14 | 24 | 28 (one run) |
| Blocked presses | not comparable | 22 | 30 | 16 | 25 | 12 |
| Repeated blocks across decisions | 6.5 | 4 | 5 | 1 | 2 | 0 |
| Cost per decision | $0.00038 | $0.00038 | $0.00047 | $0.00047 | $0.00082 | $0.00077 |

**What R5 showed.**

1. **The worst batch, and again the opening is where it lost.** Four of five runs reached
   Oak's trigger only at steps 84 to 111, after searching Pallet Town for "the Gym" (27 to
   45 thoughts naming Pewter or a gym before the starter; "I'm at (9, 7) in Pewter City" by
   step 24). They also spent 40 to 53 steps in the houses, probing untried cells as in R4.
   By the time they had a Pokémon there were 45 to 62 steps left, and only one run reached
   Route 1, at step 194. Across the four batches with the position line, 13 of 20 runs
   reached the trigger after step 30, against none of R1's 5: about 1.5% by chance
   (one-sided Fisher exact test). The baseline's median starter at step 55 suggests it
   rarely took the detour either.
2. **The agent uses `move_to` a lot, for short hops.** It chose it for 53 to 87 of its 200
   decisions, with a median route of 4 cells. Most walks arrived (31 to 49 a run). Where it
   did, blocks fell to the lowest of any batch (median 12) with almost no repeats. On
   ground the map already knows, routing works.
3. **Where the map is wrong, routing makes things worse.** In run 4cf2, after the starter
   dialogue, the agent believed it had Charmander (it had dismissed the prompt, so its party
   was empty), and Oak's script stopped it each time it reached the exit row ("Don't go away
   yet!"). It called `move_to` toward the exit 48 times in 90 steps, and each walk was
   blocked. Two things made the router's plans worse than useless:
   - *Turns into walls are not recorded.* A press that turns the player toward a wall
     without moving is reported as "turned", which the map takes as no evidence and the walk
     does not stop at. The router kept planning through such cells, such as UP from (9, 2).
   - *Unknown cells outside the room count as possible paths.* The map shows the black
     border around indoor rooms as untried "?" cells, so with the room's real paths blocked,
     the cheapest route left the room: from (9, 2) to (6, 9) it planned UP, RIGHT, RIGHT
     into x = 11, outside the lab's walls. The agent noticed ("the planner keeps routing
     through the blocked cell at (10, 2)") and went back to pressing buttons by hand.
4. **Refused calls:** each run had 1 to 3 `move_to` calls refused because text, a menu or a
   scene was on screen (9 in all). No call was refused for having no route.
5. **Cost per decision is about the same as R4** ($0.00077; $0.80 for the batch). Routing
   saves output tokens on long walks but the map still dominates the input.

**Reading.** `move_to` does what it was built for on known ground: fewer blocks and almost no
repeats. But in this batch the agent mostly needed to know where it was and what the game
wanted, not how to get somewhere, and routing could not help with that. Where the map was
wrong, it made the agent's mistakes faster.

## Turns are blocks

A recount of every batch treating "turned" presses as blocked:

| | R1 | R2 | R3 | R4 | R5 |
| --- | --- | --- | --- | --- | --- |
| Blocked presses, median | 32 | 52 | 30 | 42 | 27 |
| Repeats within an action, median | 7 | 12 | 4 | 8 | 5 |
| Repeats across decisions, median | 5 | 6 | 3 | 3 | 4 |
| "Turned" presses, all five runs | 82 | 123 | 56 | 101 | 120 |

The ranking does not change: R3 has the fewest blocks and repeats among the batches that
reached Route 1. But it changes three things:

- `stop_on_blocked` lets about half the within-action repeats through, because the first
  hit on a wall usually comes with a change of direction.
- The learned map misses those walls, and `move_to` routes through them.
- The press report tells the agent "DOWN turned without moving", which is true but does not
  say there is a wall.

In Red a direction press that changes facing and does not move happens only when the way is
blocked (227 of 228 follow-up presses in the same direction were blocked), so treating it as
a block would not give the agent anything a player lacks: a player sees and hears the bump.

## R5n: `move_to` with notes: not run

The plan ended with R5 plus notes, to see whether notes add anything once a map exists. It
was not run: R5 showed that the map and router have known defects (turns not counted as
blocks, routes through unseen cells), and the opening problem in batches with the position
line would dominate any difference. It is worth running once those are dealt with.

## Open problems, in order of importance

1. **Area numbers without place names mislead the agent in the opening.** With the
   position line on, 13 of 20 runs spent 20 to 90 steps searching Pallet Town for Brock's
   Gym, against none of 5 without it. The agent fills the unnamed "Area 0" with the goal's
   "Pewter City". Several runs lost the whole game to this.
2. **A turn into a wall is not counted as a block** (227 of 228 follow-up presses were
   blocked). The action does not stop, the map does not learn the wall, `move_to` routes
   through it, and the press report says only "turned without moving".
3. **The learned map turns untried cells into goals.** With the map on, the agent probes
   room walls cell by cell for exits that are not there: one run spent 128 of 200 steps in
   the two houses.
4. **The router plans through cells the agent has never seen it can stand on**, including
   the black border around rooms, so when the real paths are blocked its routes leave the
   room.
5. **The map says how to get somewhere, not which way is forward.** One R4 run followed
   open columns on its map back into Pallet Town.
6. **The agent misreads game state it cannot get from navigation:** one R5 run believed it
   had a starter it had dismissed and spent 90 steps trying to leave the lab.
7. **At 200 steps, navigation gets about a third of the decisions.** In the 16 runs that
   reached Route 1, text, menus and battles took 114 to 160 of 200, so milestone counts at
   this cap say little about navigation aids; how far up Route 1 runs get, and blocks
   and repeats, say more.
8. **Malformed actions persist:** 0 to 8 a run, mostly sequences over 10 buttons.
9. **Some runs have many steps with no stated thought** (up to 48 of 200 in R3), for a
   reason not yet known.

## Conclusions

- **The coordinate grid on the screenshot is the aid that helped.** With it, all five runs
  reached Route 1 and got about 10 rows further up it than any other batch (median y = 14
  against 24), with the fewest blocks and repeats. It costs nothing per decision over
  position text. It lets the agent name the cells of what it sees, which position text
  alone does not.
- **Stopping at the first block helps at no cost**, though less than it seemed: it halves
  repeats within an action rather than removing them, because of turns into walls.
- **Position text alone did not help, and probably hurt the opening.** On Route 1 it made
  no measurable difference; in Pallet Town it went with long searches for the wrong town.
- **The learned map and `move_to` work as designed where the agent is on the right track,
  and not otherwise.** On Route 1 the map let one run past an obstacle in 5 decisions that
  took another 80, and `move_to` gave the fewest blocks of any batch. But the map also drew
  the agent into exhaustive exploration, routing made wrong beliefs faster to act on, and
  together they nearly double the cost per decision ($0.00077 to $0.00082 against
  $0.00047).
- **Reaching Viridian in 200 steps did not change** (1/5 in R1 to R4, 0/5 in R5, against
  0/6 in the baseline). At this cap the opening's text and battles leave too few steps for
  navigation to show in milestones.
- **The best setup for now is R3**: stop on blocks, press reports, position and the grid,
  with the map and `move_to` off until the problems above are fixed. The next changes to
  consider are, in order: count turns into walls as blocks; name places, or word the
  position so the start town is not read as a new area; keep routes on cells seen to be
  walkable; and stop the map presenting walls as leads. Each should be checked with a batch
  against R3 before longer runs.
