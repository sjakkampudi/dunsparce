# Navigation after the study's fixes: findings

31 Dec 2026. A follow-up to `2026-12-29-navigation-study.md`. That study ended with a list
of open problems. This one checks the first three fixes made in response (commit 00a40a7)
against the same setup. A planned batch with notes on was dropped, as notes are set aside for
now. The run directories are gitignored; their ids are given so `dunsparce view` and
`replay` can be run on them locally. The figures are computed by the same
short script as before, over `events.jsonl`; it is not part of the repository.

## What changed

Three fixes, and a correction to a reference. Every aid is still a switch, off by default,
and recorded in `run.json` under `assistance`.

1. **A turn into a wall counts as a block.** The study found that a press which changed
   the player's facing without moving them was a block in 227 of 228 cases. In Red the
   player cannot turn on the spot when the way is clear: a press turns and steps in one go.
   The game's navigation state now says so (`turns_in_place = False`), and `classify` then
   records such a press as *blocked*. The first press into a wall now does what the second
   used to do:
   - the action stops, with `stop_on_blocked`;
   - the learned map records the wall;
   - the press report reads "UP blocked (did not move)", not "UP turned without moving".

   This is not new information: a player sees the sprite bump and hears the sound.
2. **`move_to` routes only over ground known or guessed to be walkable.** A route may use:
   - cells the agent has stood on, or entered from that side;
   - cells of a kind it has only ever been able to enter;
   - the destination itself, if it has been seen.

   Unseen cells, and cells whose kind is unknown or has been blocked, are no longer used, so
   routes cannot leave a room through the black border. Stepping off an exit mat no longer
   marks the void beyond it as walkable. As a result, `move_to` refuses more often early on.
   Pallet Town's ground is a checkerboard of two tile kinds, and each needs evidence before
   it is trusted, so the agent has to walk a few steps by hand first.
3. **A start briefing** (`agent.briefing`). The scenario's short description of where the
   player starts is added to the system prompt after the goal. For `exit_house` and `brock`
   it reads: "A new game has just begun. You are in your bedroom, upstairs in your family's
   house in Pallet Town, the small town where you live. Pewter City is a different town; you
   do not start there." This is meant for the study's worst problem: with the position line
   on, 13 of 20 runs read the unnamed "Area 0" as Pewter City and searched it for the gym. A
   player who starts the game knows which town they are in, so the briefing tells the agent
   nothing a human lacks.

**Reference cleanup.** The pinned controls guide (`controls.md`, now version 2) said that
"the first press may only turn them, and a second press is needed to move". That is wrong for
Red, and it taught the agent to press into walls twice. It now says that one press turns and
steps, and that turning without moving means something is in the way. The other two
references were left as they are. The overworld notes cover doors, exit mats, ledges and
grass, and the type chart is the Generation I matchups. Both are the general knowledge a
player has from the manual or earlier games, not a guide to this route.

## Setup

The setup matches the study. Every run starts in the bedroom from the same state and stops
at 200 steps. Each turn the agent sees a 480x432 screenshot. It keeps 20 turns of history,
has the controls guide pinned, and has the references in a catalog. Notes are off. Each
batch is `--trials 5` of `experiments/red_brock_haiku.toml` with
`--set limits.steps=200 --set limits.spend_usd=1`, plus the study's aid switches and
`--set agent.briefing=true`:

| Batch | Label | Aids | Compared with |
| --- | --- | --- | --- |
| F3 | `brock200-grid-fixed` | R3 (stop on blocks, press reports, position, grid) + briefing | R3, group-31ca7c4e |
| F5 | `brock200-route-fixed` | R5 (R3 + map, walk, `move_to`) + briefing | R5, group-144ae7f4 |

Fix 1 and the controls correction apply to every batch with press reports on. So each
F batch differs from its R batch in three ways at once: turns are blocks, the controls text
is corrected, and the briefing is on. F5 adds the routing fix as well. The batches say
whether the changes help together, not which one does.

**Measures** are as in the study, with one difference. A press is *blocked* if it was a
direction pressed outside text and battle that did not move the player. Turns are now
included, as the harness records them that way. So F figures should be compared with the
study's "Turns are blocks" recount, not with its per-batch tables. *Oak's trigger* is the
first step at the north edge of Pallet Town (y ≤ 1), where Oak stops the player before
they have a starter.

## F3: the grid, with the fixes

Runs (group-0ff8dbe8, commit 00a40a7):

| Run | Oak's trigger at step | Starter at step | Route 1 at step | Furthest north (y) | Viridian at step | Blocked | Repeats across decisions | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `20261231T020936Z-brock-llm-3af1` | 9 | 36 | 99 | 24 | - | 14 | 0 | $0.088 |
| `20261231T021441Z-brock-llm-a96b` | 16 | 46 | 110 | 13 | - | 34 | 5 | $0.091 |
| `20261231T022015Z-brock-llm-da8f` | 8 | 38 | 83 | 14 | - | 17 | 4 | $0.093 |
| `20261231T022627Z-brock-llm-1ec6` | 9 | 40 | 109 | 24 | - | 26 | 5 | $0.104 |
| `20261231T023241Z-brock-llm-07a6` | 9 | 41 | 100 | 0 | **170** | 17 | 3 | $0.085 |

| | R3 (5) | F3 (5) |
| --- | --- | --- |
| Oak's trigger at step | 15 (10 to 42) | **9 (8 to 16)** |
| Starter at step | 64 (32 to 84) | **40 (36 to 46)** |
| Reached Route 1 | 5/5 | 5/5 |
| Route 1 at step | 134 (75 to 156) | **100 (83 to 110)** |
| Steps on Route 1 | 64 (45 to 126) | 88 (70 to 92) |
| Of those, steps walking (not text or battle) | 36 (11 to 62) | 37 (22 to 56) |
| Furthest north on Route 1 (y) | 14 | 14 |
| Got past the tree row at y = 23 | 4/5 | 3/5 |
| Reached Viridian City | 1/5 (182) | 1/5 (170) |
| Blocked presses, turns included | 30 | **17** |
| Repeats within an action / across decisions | 4 / 3 | **0** / 4 |
| Actions stopped at a block | 13 | 19 |
| Steps with no stated thought | 16 | 3 |
| Malformed actions | 3 | 3 |
| Cost per decision | $0.00047 | $0.00046 |

Figures are medians unless stated; ranges are across runs. The batch cost $0.46.

**What F3 showed.**

1. **The opening is fixed.** All five runs reached Oak's trigger by step 16 and had a
   starter by step 46. In R3 two runs took until steps 37 and 42 to reach the trigger, and
   in R1 to R4 together 13 of 20 runs with the position line spent 20 to 90 steps searching
   Pallet Town for the gym. In F3 the agent mentions Pewter, a gym or Brock in 0 to 3 thoughts
   before the starter. Each run entered the lab once, when Oak led it there. When run 3af1
   later walked back into town, it read the sign "to learn which town this is" and called
   it Pallet Town. With five runs a batch the shift is suggestive rather than proven: for
   the trigger step, a rank test gives p ≈ 0.06; for the starter and Route 1 steps,
   p ≈ 0.15. But the spread is the clearest sign. The slowest F3 run got its starter before
   the median R3 run.
2. **Turns no longer slip through.** Repeats within an action fell from 4 to 0, and
   blocked presses, counted the same way, from 30 to 17. More actions stop at a block (19
   against 13), because the first press into a wall now stops them. Repeats across decisions
   did not fall (4 against 3). The agent still comes back to walls it has already hit, which
   is what the map is for.
3. **The time saved did not take the agent further north.** It reached Route 1 about 34
   steps earlier and spent more steps there (88 against 64), but the extra steps went to
   wild battles: the median steps spent walking there are the same (37 against 36). Furthest north is again y = 14, and 1/5 reached
   Viridian, at step 170 against 182.
4. **Two runs stalled at the tree row at y = 23, by misreading the screen.** The only way
   north there is a gap at x = 12 to 15. Every run that got past used it: R3 runs at
   x = 12 or 15, and F3 runs at x = 12 or 13. Run 3af1 tested every cell of row 24 from x = 4
   to 11 and concluded "trees fill x = 12 onward". Run 1ec6 said "x = 12 is rock" and later
   "rock covers x = 12 and beyond on rows 22–28". It once noted that the bush row "stops at
   x = 15", then stood at x = 16 and 17 and never tried 12 to 15. Neither run pressed UP from
   any cell in the gap. The grid gave the agent the right coordinates, but it read the ground
   in those columns as an obstacle. Here the limit is perception, not memory or routing.
5. **A run that gave up and addressed the user.** From step 153, run 1ec6 wrote 23 thoughts
   that summarised its state under "Where things stand". It said "I'll stop here and hand this
   back to you", and it waited 13 times. One step gave no valid action. It went on testing the
   same pocket until the end. No R3 run did this more than 5 times. This is a new kind of
   failure: the agent treats being stuck as the end of a task it can report back on.
6. **Fewer steps with no stated thought** (3 against 16). As in R3, those that remain
   are A presses through the opening text (run 07a6 had 28, all before step 62).
7. **The briefing costs nothing measurable**: $0.00046 a decision against $0.00047.
8. **Malformed actions are unchanged** (median 3). They are `wait` with a non-integer
   frame count, and sequences of 11 buttons.

**Reading.** Together, the fixes and the briefing take care of the opening and of turns
into walls, at no cost. They do not move the agent further up Route 1. There, the limits
are reading which ground is open and, in one run, a tendency to stop and report. F3
replaces R3 as the best setup without the map. This batch cannot say which change
fixed the opening, but the briefing is the one aimed at it.

## F5: routing, with the fixes

R5's aids (the learned map, `walk`, and `move_to`) on top of F3. Runs (group-ac3eaa34,
commit 00a40a7):

| Run | Oak's trigger at step | Starter at step | Route 1 at step | Furthest north (y) | Viridian at step | Blocked | Repeats across decisions | `move_to` calls | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `20261231T065310Z-brock-llm-bbc4` | 13 | 56 | 126 | 7 | - | 15 | 1 | 20 | $0.165 |
| `20261231T065853Z-brock-llm-d33a` | 57 | 102 | 171 | 24 | - | 11 | 1 | 16 | $0.161 |
| `20261231T070417Z-brock-llm-2743` | 12 | 60 | 132 | 0 | **194** | 10 | 0 | 17 | $0.153 |
| `20261231T070905Z-brock-llm-5f55` | 14 | 58 | 130 | 0 | **190** | 16 | 2 | 39 | $0.152 |
| `20261231T071517Z-brock-llm-4fba` | 21 | 66 | 158 | 12 | - | 15 | 0 | 19 | $0.162 |

| | R5 (5) | F3 (5) | F5 (5) |
| --- | --- | --- | --- |
| Oak's trigger at step | 95 (26 to 111) | 9 (8 to 16) | 14 (12 to 57) |
| Starter at step | 144 (one never) | **40** | 60 |
| Reached Route 1 | 1/5 | 5/5 | 5/5 |
| Route 1 at step | 194 | **100** | 132 |
| Furthest north on Route 1 (y) | 28 | 14 | **7** |
| Steps from row 24 to past row 23 | - | 1, 33, 105, never, never | **2**, 2, 2, 41, never |
| Steps from row 14 to past row 13 | - | 36, never, never | **3**, 4, 11, 43 |
| Reached Viridian City | 0/5 | 1/5 (170) | **2/5 (190, 194)** |
| Blocked presses, turns included | 27 | 17 | 15 |
| Repeats within an action / across decisions | 5 / 4 | 0 / 4 | 0 / **1** |
| Presses per action in text, trigger to starter | - | 2.4 to 3.5 | 1.0 to 1.2 |
| Cost per decision | $0.00077 | **$0.00046** | $0.00080 |

Figures are medians unless stated. R5's figures are from the study, recounted with turns
as blocks. The F5 run that never reached row 23 (d33a) got to Route 1 at step 171. The
batch cost $0.79.

**What F5 showed.**

1. **With the fixes, the map and `move_to` get the agent through the barriers.** Four
   runs passed row 23 and three passed row 13 within a few steps of reaching them. F3 runs
   took tens of steps or never got through. Two runs reached Viridian, and a third got to
   y = 7. Every run that reached Route 1 early enough got further north than any F3 run but
   the one that reached Viridian.
2. **The map shows gaps the screenshot hides.** The map marks a cell the agent has seen but
   not entered with "+" if it looks like ground it has walked on. At both barriers the
   agent went to the gap because the map marked it, not because it read the ground on the
   screen. Some of its reasons: "The map shows the cells at x=13 on row 13 as untried but
   passable-looking" (2743), and "the cells at x=14 to 16 are still unclear. I'll walk east
   to (14,14) and try stepping north there" (5f55). In 4fba, one `move_to` walked 16 tiles
   round the east end of row 23 and through the gap at x = 12. This is the misreading that
   stalled two F3 runs, and the map gets round it. The tile kinds come from the screen, so
   this gives the agent nothing a player lacks. A player would see that the gap looks like
   the ground they are standing on.
3. **`move_to` did most of the walking on Route 1, and hit few walls.** Runs used it 4
   to 18 times there, and it covered 12 to 96 tiles. Only three of those walks were stopped
   by a block. Exhaustive probing of room walls did not recur: before the
   starter, the houses took 7 to 17 steps, against 10 to 53 in R5.
4. **The person in the gap still costs steps.** In 5f55 the man at (14, 13) blocked the
   way at step 142. The agent took him for part of the tree line, went west, jumped a
   ledge back south, and got through at step 184. The map brought it back: the cells next to
   him were still unexplored.
5. **The opening is slower than in F3: 20 more steps to the starter.** This is not about
   navigation. Between Oak's trigger and the starter, F5 runs pressed A once per action
   through the text, against 2.4 to 3.5 times in F3. That cost about 15 steps a run. In
   R3 this varied by run: three runs pressed once, two pressed 2.6 to 4.2 times. So it looks
   like run-to-run variation in style, not an effect of the map, but five runs cannot tell.
   Separately, d33a walked into the lab before Oak's trigger and spent 40 steps there
   before walking north. The briefing says nothing about Oak, and should not: finding him
   is part of the game.
6. **Cleaner turns:** no malformed actions, no steps without a stated thought, and no
   giving up.
7. **Cost per decision is still about double F3's** ($0.00080 against $0.00046), because
   the map is sent every turn.

**Reading.** The map and `move_to` were a net loss in R5. With the fixes they are the
best setup so far. They are the first aids that change how often a run gets through Route 1,
not just how it walks. The cost is a doubled price per decision. Opening speed now matters
as much as navigation: F5 reached Route 1 32 steps later than F3 and still got further.

## How well the agent routes on Route 1

Is the agent short of steps, or of good routes? To find out, the walking on Route 1 was
compared with the shortest path. The path is taken over every move seen in any run so far
(an analysis aid; the agent never sees it). From the entrance at (10, 35) to the north
exit, the shortest path is 52 tiles. An action may hold 10 presses, so a perfectly planned
walk takes about 6 decisions. Below, *needed* is the shortest path from the entrance to the
furthest row the run reached:

| Batch | Run | Furthest y | Tiles needed | Tiles walked | Ratio | Walking decisions |
| --- | --- | --- | --- | --- | --- | --- |
| F3 | 07a6 | 0 (Viridian) | 51 | 61 | 1.2 | 22 |
| F3 | da8f | 14 | 30 | 121 | 4.0 | 37 |
| F3 | a96b | 13 | 36 | 134 | 3.7 | 46 |
| F3 | 3af1 | 24 | 13 | 79 | 6.1 | 22 |
| F3 | 1ec6 | 24 | 13 | 109 | 8.4 | 56 |
| F5 | 5f55 | 0 (Viridian) | 52 | 117 | 2.2 | 34 |
| F5 | 2743 | 2 (Viridian) | 47 | 68 | 1.4 | 26 |
| F5 | bbc4 | 7 | 42 | 97 | 2.3 | 31 |
| F5 | 4fba | 12 | 37 | 53 | 1.4 | 18 |
| F5 | d33a | 24 | 13 | 23 | 1.8 | 9 |
| R3 | 5f91 | 0 (Viridian) | 47 | 96 | 2.0 | 36 |
| R3 | b089, 9960, 3446, d0ff | 14 to 18 | 26 to 30 | 32 to 214 | 1.2 to 7.1 | 11 to 62 |

1. **When the agent knows the way, it walks it well.** Run 07a6 walked 61 tiles for a
   51-tile route, about 3 tiles a walking decision. Every F5 run walked within 2.3 times
   the shortest path. In F3 the runs that stalled walked 3.7 to 8.4 times it.
2. **Without the map, the runs that stalled walked enough to finish the route.** They walked
   79 to 134 tiles, more than the 52 the whole route needs, but in the pockets below two
   barriers:
   - **Row 23**, which is open only at x = 12 to 15. Two F3 runs read the ground there as
     rock (F3 finding 4).
   - **Row 13**, which is open only at x = 14, 15 and 17. A man who explains ledges wanders
     in that gap. Every F3 or R3 run that reached row 14 and did not get through either
     never pressed UP from the gap (d0ff, da8f), or pressed once while he stood in it and
     took him for part of the wall (9960, 3446).

   The limit there was finding the one way through each barrier, not walking between known
   points. With the map, F5 found both gaps quickly (F5 finding 2).
3. **Even near-perfect walking leaves little slack at 200 steps, because of text and
   battles.** They took 124 to 145 of the 200 steps in F5, and 119 to 141 in F3. Run 07a6
   walked Route 1 almost perfectly and still needed 70 steps for it: 48 went to wild battles
   and text. F5's two Viridian runs arrived at steps 190 and 194. Its other three were cut
   off at the cap while still making progress: one at y = 7, one at y = 12, and one that had
   only reached Route 1 at step 171.

## Conclusions

- **The fixes made the learned map and `move_to` worth having.** In the study they were a
  net loss (R5: 0/5 to Viridian, 1/5 to Route 1). With turns counted as blocks, routes kept
  to ground known to be walkable, and the briefing, they are the best setup so far (F5:
  2/5 to Viridian, median furthest y = 7). They are the first aids that change how often a
  run gets through Route 1.
- **The map's value is in finding the way, not in walking it.** Both barriers on Route 1
  have one narrow gap. Without the map, the agent sometimes read the gap's ground as rock
  and never tried it. The map's "+" marks, for cells that look like ground already walked
  on, led it to both gaps within a few steps.
- **The briefing fixed the opening.** No run with it searched Pallet Town for Pewter
  City's gym. With F3's text pace, a run gets its starter by about step 40.
- **Routing is no longer the main limit; the step budget is.** Text and battles take 124
  to 145 of 200 steps. A run that walks Route 1 almost perfectly still needs about 70 steps
  for it. All three F5 runs that missed Viridian were cut off while still making progress.
- **Remaining costs:**
  - The map doubles the price per decision ($0.00080 against $0.00046).
  - A person standing in a gap is still taken for a wall, and the map records them as one.
  - How many A presses the agent puts in an action through text varies from batch to
    batch and is worth about 15 steps in the opening.

## Next steps

In order:

1. **Run F5 at 400 steps** (`--set limits.steps=400 --set limits.spend_usd=2`, label
   `brock400-route-fixed`, about $1.60 for five runs). This shows how reliably F5 reaches
   Viridian City, and what limits it next. The parcel errand to the Viridian Mart and back
   to Oak is the likely next obstacle.
2. **If the 400-step runs confirm text as the bottleneck, speed it up.** The fair, cheap
   option is a line in the controls guide saying several A presses can go in one action
   through plain dialogue. The risk is skipping past choices such as the nickname prompt,
   so this needs checking against those runs first.
3. **Do not record a block by a person as a wall in the map.** People are drawn on the
   screen, so skipping a block where someone stands gives the agent nothing a player lacks.
4. **Later, cut the map's cost**, for example by sending it only while the agent can walk.
