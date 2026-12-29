# Agent

A model plays from the bedroom to Oak's lab using the tools.

## Sub-features

- `tools` press buttons, wait, take screenshots, and save and load states.
- `text-view` describes the screen as a small map or its text. `--view screen` sends images instead.
- `play-out` (text view) runs dialogue, battle messages and scripted scenes to the next decision, and returns everything said. Queued presses are dropped when text appears.
- `--explore` adds encouragement to the instructions, and points out repeated text and doors seen but not used. `--nudges N` asks the model to go on, up to N times, when it replies without acting. Both are off by default so that runs can be compared, and are recorded in `run.json`.
- `goal` ends the run when the game's map is the lab, whatever the model says.
- `limits` stop it at `--max-steps` or `--max-cost`.
- `journal` records doors seen, doors used and text read, by turn, in `run.json`. The agent only hears about it with `--explore`.
- `runs` rebuilds a page per run in `artifacts/agent/`, with an index.

## How to get to it (user POV)

- `uv run agent`, with `ANTHROPIC_API_KEY` set.

## Driving it with pytest and `uv run agent`

Preconditions: the ROM is installed. A live run needs the developer's key and costs money: ask first.

- **Without a model.** `uv run pytest tests/test_agent.py` has a scripted player reach the lab through the real tools.
- **With a model.** Run `uv run agent`. Run `uv run runs`, open the newest run, and check that its last turn shows what the output says.

## Gotchas

- After changing `viewer.py` or `web/`, open a run in a browser: step, play, drag the slider and click a row in the storyline. Tests cover the data, not the page.
- Whether the player has control is found by pressing Start and undoing it, not from memory. Pressing buttons in a scene that ignores them once cost about 40 turns in a run.
- `--explore` may only repeat back what the agent was shown. Do not add knowledge of the game to it.
- Never print, save or ask for the API key.
- The first real runs (Haiku 5.5, 2026-12-28) reached the lab in 26 and 20 calls, but views taken while a door was loading mixed two maps and swallowed presses. Tools now wait. When a model seems confused, read `messages.json` for a wrong view before blaming the model.
- A scripted player reaching the lab says nothing about whether a model can.
- The text view is only as good as the reads in [memory.md](memory.md). Run `uv run evidence` after changing `red_view.py`.
