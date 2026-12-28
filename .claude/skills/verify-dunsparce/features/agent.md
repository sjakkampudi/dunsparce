# Agent

A model plays from the bedroom to Oak's lab using the tools.

## Sub-features

- `tools` press buttons, wait, take screenshots, and save and load states.
- `text-view` describes the screen as a small map or its text. `--view screen` sends images instead.
- `goal` ends the run when the game's map is the lab, whatever the model says.
- `limits` stop it at `--max-steps` or `--max-cost`.

## How to get to it (user POV)

- `uv run agent`, with `ANTHROPIC_API_KEY` set.

## Driving it with pytest and `uv run agent`

Preconditions: the ROM is installed. A live run needs the developer's key and costs money: ask first.

- **Without a model.** `uv run pytest tests/test_agent.py` has a scripted player reach the lab through the real tools.
- **With a model.** Run `uv run agent`. Open `replay.gif` in the folder it prints and check that it ends where the output says.

## Gotchas

- Never print, save or ask for the API key.
- The first real runs (Haiku 5.5, 2026-12-28) reached the lab in 26 and 20 calls, but views taken while a door was loading mixed two maps and swallowed presses. Tools now wait. When a model seems confused, read `messages.json` for a wrong view before blaming the model.
- A scripted player reaching the lab says nothing about whether a model can.
- The text view is only as good as the reads in [memory.md](memory.md). Run `uv run evidence` after changing `red_view.py`.
