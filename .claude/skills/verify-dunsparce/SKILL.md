---
name: verify-dunsparce
description: Prove that dunsparce works on the real Pokémon Red, with screenshots. Use after changing emulator, memory, view, tool, agent, hunt or bootstrap code, when adding or changing a memory address, and before committing or claiming something works.
---

# Verify dunsparce

The app is Pokémon Red running headless in PyBoy, driven by button presses. Read [features/README.md](features/README.md), then the file for the feature you changed.

## Launch

`uv run bootstrap` installs dependencies, finds and checks the ROM, and runs the tests. Ready means it ends with `ROM: ready` or `ROM: verified`, no skipped tests, and exit code 0.

If it finds no ROM, ask the developer for theirs (`--rom path`). Never download one. Nothing stays running, so there is no teardown.

## Doctor

`uv run evidence --doctor` checks the ROM's hash and prints the PyBoy version. It changes nothing. Run it first when results look odd.

## Drive

- `uv run ruff check`, `uv run ruff format`, then `uv run pytest`. Fix lint findings in the code; do not add `noqa` or ignore rules without asking.
- `uv run evidence` plays from power-on to the first rival battle and compares every memory read with the screen. About 20 seconds.
- For anything else, drive `Emulator` through the real buttons with `press`, or the route helpers in `starter.py`.

Runs are independent: each `Emulator` holds the ROM in memory and never writes a save, so several can run at once.

## Evidence

- Everything goes to `artifacts/`, one folder per run. It is gitignored because screenshots contain the game's art. Never commit them.
- **Open the screenshots.** A passing check means the comparisons held, not that the right screen was reached.
- Compare memory with something that is not memory: pixels, sprites the hardware drew, or a number printed on a screen. Two memory reads agreeing proves nothing.
- Capture the action and the state after it, not only the final screen.
- Use buttons, not memory writes or the wrapper's setters. A state the game did not reach by itself proves nothing about reading it.

## Report

Say which commands ran, which screenshots you looked at, and what was skipped. If the ROM tests were skipped, say "passes without the game". A green GitHub Actions run also means only that: it has no ROM.

## Cleanup

Nothing to stop. Keep `artifacts/evidence/`; it is the proof.
