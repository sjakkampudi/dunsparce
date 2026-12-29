# Memory reads

What the code believes about the game (position, walls, doors, people, text, party, battle) comes from fixed addresses. A wrong one returns a believable wrong number, so each needs evidence from the screen.

## Sub-features

Every address in `Address` (`src/dunsparce/red_memory.py`) has a row. A test fails if a row is missing or its address differs, with or without the ROM. Only fill in `Seen` with something you saw in a screenshot from the current code.

| Name | Address | Check | Seen on 2026-12-25, PyBoy 2.9.1 |
| --- | --- | --- | --- |
| `SPRITES_1` | `0xC100` | sprites, walls | Orange boxes on Mom, Oak, rival and aides, cyan on Poké Balls and Pokédexes; none on empty floor |
| `PLAYER_FACING` | `0xC109` | facing | Player drawn facing the stated way in the bedroom, Pallet Town and the lab |
| `SPRITES_2` | `0xC200` | sprites, walls | Same boxes, on the right squares |
| `TILE_MAP` | `0xC3A0` | text | Oak's "Hey! Wait!", nickname question, menus and stats all match word for word |
| `IS_IN_BATTLE` | `0xD057` | battle | `none` in the lab, `trainer` with Squirtle on screen |
| `PARTY_COUNT` | `0xD163` | party | 0 in the bedroom; 1 with one Pokémon in the party menu |
| `PARTY_MON_1_LEVEL` | `0xD18C` | party | 5, and `:L5` in the menu |
| `CURRENT_MAP` | `0xD35E` | doors, by eye | 38 bedroom, 37 ground floor, 0 outdoors, 39 Blue's house, 40 lab |
| `PLAYER_Y` | `0xD361` | scroll | Doors, walls and people line up with the picture |
| `PLAYER_X` | `0xD362` | scroll | Same |
| `WARP_COUNT` | `0xD3AE` | doors | 3 in Pallet Town, and all three doors were entered |
| `WARPS` | `0xD3AF` | doors | Blue boxes on Red's door, Blue's door and the exit mats |
| `SIGN_COUNT` | `0xD4B0` | signs | 4 in Pallet Town, and all four were read |
| `SIGNS` | `0xD4B1` | signs | Gold boxes on the house, town and lab signs; each opened its own text |

Two reads go through PyBoy's wrapper instead: `game_area_collision()` (check: walls; red boxes on furniture, buildings and fences) and `party` (check: stats; HP and all four stats follow from the DVs).

## How to get to it (user POV)

- `read_state()` and the agent's text view show these values.
- The hunt and the scripted route depend on them.

## Driving it with `uv run evidence`

Preconditions: `uv run evidence --doctor` passes.

- **Collect.** Run `uv run evidence`. Every line says `PASS` and it exits 0.
- **Look.** Open every numbered PNG in the folder it prints. Left is the real screen, the middle has memory's claims drawn on it, and the right lists them. Do what the `CHECK BY EYE` line says.
- **Watch.** `playthrough.gif` shows the boxes at every step.
- **Add an address.** Put it in `Address` and read it through a function in `red_memory.py`. Extend the route in `evidence.py` to a place where its value changes, and compare it with something on screen. Then add its row here.
- **Test the check.** Change the address by 1 and run `uv run evidence`. It must fail. Then change it by -1. Put it back afterwards. When this was written, all 28 such changes were caught.

## Gotchas

- Checks need a value that changes. `IS_IN_BATTLE` off by one once passed, because the next byte is also zero outside battle and nonzero inside. The exact value, `trainer`, told them apart.
- Not covered yet: wild and lost battles, a party of more than one, and any map beyond Pallet Town. Prove them before relying on them.
- People and the player are drawn 4 pixels above their square, so boxes look slightly low. Someone mid-step is already counted on the square they are entering.
- `species_id` is the game's internal number, not the Pokédex number: Charmander is 176, not 4.
- Going through a door, `CURRENT_MAP` changes first, and position, doors, people and walls follow about a second later. Read them only after `LOAD_FRAMES`.
- At the nickname prompt the party has one entry full of zeros. The game fills it in after the answer.
- People (`N`), Pokémon (`P`) and objects (`O`) are told apart by sprite picture, using lists in `red_view.py`. Only a few pictures have been seen on screen: people, Poké Ball, Pokédex, a bird and a clipboard.
- Bookcases, PCs and TVs can be read in the game but are part of the scenery, so the map still shows them as `#`.
