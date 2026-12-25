# Dunsparce verification map

The maintained list of what to prove and how. Read this, then the file for the feature.

## Preconditions

- `uv run evidence --doctor` prints `ROM verified`.
- Commands run from the repository root.

## Conventions

- Scripted routes start from power-on in a new `Emulator`. The same inputs always give the same result.
- Wait for a screen or a position, with a limit. Do not add fixed waits to make a run pass.
- If a journey cannot be completed, report the failure and add the reason to `Gotchas`. Do not weaken it.

## Features

- [Memory reads](memory.md): every address, and the evidence that it is right.
- [Starter hunt](hunt.md): the route to a starter, the search and the replay.
- [Agent](agent.md): the tools, the text view and a run to Oak's lab.

When you add a feature, add a file with these four headings: `Sub-features`, `How to get to it (user POV)`, `Driving it with <harness>` and `Gotchas`.
