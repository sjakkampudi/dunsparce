---
name: pyboy-best-practices
description: Best practices for PyBoy, the Python Game Boy emulator. Use when writing, reviewing or debugging code that imports pyboy, including input, save states, memory reads, hooks, parallel runs and RL environments.
---

# PyBoy best practices

Checked against PyBoy 2.9.1. Items marked **[tested]** are behaviours observed on that version that the docs omit or understate; re-check them after an upgrade. The API is v2: code using `get_memory_value`, `botsupport_manager`, `screen_image()`, `window_type` or `openai_gym` is v1 and needs porting.

Three ideas drive most of the rules:

- **Settled**: no button is held and no release is queued. Save and load only when settled.
- **Deterministic**: the same state, inputs, frame counts and constructor options give the same result. Every variation must be introduced on purpose.
- **Headless**: emulate without a window, and render only frames that something will look at.

## Core helpers

Start from these instead of scattering raw `tick` and `button` calls.

```python
import io
from pyboy import PyBoy

BUTTONS = ("a", "b", "start", "select", "up", "down", "left", "right")


def make(rom, **kwargs):
    """Headless instance, unlimited speed."""
    pyboy = PyBoy(str(rom), window="null", sound_emulated=False, **kwargs)
    pyboy.set_emulation_speed(0)
    return pyboy


def step(pyboy, button=None, hold=8, frames=24, render=False):
    """Press, hold, release and let the game react. Ends settled."""
    if hold >= frames:
        raise ValueError("hold must be shorter than frames")
    if button is not None:
        pyboy.button(button, delay=hold)
    if not pyboy.tick(frames, render, False):
        raise RuntimeError("emulator quit")


def snapshot(pyboy):
    """Call only when settled."""
    buf = io.BytesIO()
    pyboy.save_state(buf)
    return buf.getvalue()


def restore(pyboy, state):
    pyboy.load_state(io.BytesIO(state))
```

`hold=8, frames=24` is a starting point. Tune both per game and per context: menus, walking and text accept input at different rates.

## Advancing time

- `tick(count, render, sound)` runs `count` frames and renders and samples sound only on the last. Prefer one `tick(24, False, False)` to 24 single ticks.
- `tick` returns `True` while running, so the loop is `while pyboy.tick():`. This was inverted in v1.
- `tick(0)` returns `False` without the emulator having quit **[tested]**. Skip the call when a computed wait is zero.
- Wait for a condition, with a frame limit, rather than sleeping a guessed number of frames. Poll a RAM address or tile every few frames and raise on timeout, so a missed input fails loudly.
- The null window starts at unlimited speed; other windows start at real time.

## Input

- `button(name)` holds for **one frame**, which many games miss because they do not poll input every frame. Pass `delay=` to hold longer.
- Inputs are queued and take effect on the next `tick`. Two buttons queued before one tick are pressed together; put ticks between them for a sequence.
- Use `button_press` / `button_release` for holds that span several decisions, and always pair them.
- Games need released frames between presses to register a second press of the same button.

## Save states

- Pass a **binary file object**, not a path: `open(path, "wb")` to save and `open(path, "rb")` to load.
- Keep in-memory states as immutable `bytes` and wrap them in a new `BytesIO` for each load. Loading a buffer without `seek(0)` raises.
- **Save settled.** A held button is part of the state. A state saved mid-press and loaded in another instance leaves that button held forever **[tested]**. To repair one, call `button_release` for every name in `BUTTONS`, then tick.
- **Load settled.** Queued inputs belong to the Python object, not the state, so they survive `load_state`. A stale press leaks into the restored game, and a stale release cuts a later hold short **[tested]**.
- `frame_count` is not restored **[tested]**. Track episode length yourself.
- ROM overrides (`memory[bank, addr] = x` below `0x8000`) are not in the state. Reapply them in each new instance; in the same instance they persist across loads.
- Load into the same ROM and the same `cgb` mode. Newer PyBoy versions load older states with a warning; older versions reject newer states. Keep the version locked in `uv.lock` and record it beside saved states.
- States do not work with a serial link attached.
- Loading is cheaper than saving, and both cost many frames of emulation (about 3 ms and 10 ms against 0.2 ms per frame in one test). Save once, restore many times.
- Name state files for what they contain (`level1_start.state`) and save a screenshot next to each.

## Randomness and repeated attempts

Restoring a state and replaying the same inputs gives the **same outcome every time**. A reset loop that varies nothing repeats one attempt forever.

- Vary the number of frames waited before the input that triggers the random event. Record the wait: state + wait + inputs reproduces a hit exactly.
- Different waits can still collide on the same outcome. Count distinct outcomes, not attempts.
- Take the state as late as possible, just before the random event, so each attempt is short.
- `memory[0xFF04] = x` always resets the DIV timer to 0; it cannot seed it. Game wrappers can: `start_game(timer_div=n)` and `reset_game(timer_div=n)`. Leaving `timer_div=None` picks a **random** value, so pass one whenever runs must be reproducible.
- Keep `fast_mode`, `sound_emulated` and `cgb` identical between search and replay.
- Confirm a hit by replaying it in a fresh instance, then save the state and a screenshot.

## Reading the game

Choose the cheapest source that answers the question:

1. **RAM**, `pyboy.memory[addr]`: exact values such as score, position and flags. Find addresses in a disassembly or RAM map of the game, else with `memory_scanner`.
2. **Tiles and sprites**, `tilemap_background`, `tilemap_window`, `get_sprite`, `game_area()`: what is on screen, without rendering.
3. **Pixels**, `screen.ndarray`: only when pixels are the point, such as CNN input or debugging.

Memory:

- Read ranges as one slice; it returns a new list. Both ends are required and the stop is exclusive.
- For original Game Boy (DMG) games, read work RAM **without a bank**. `memory[0, 0xD000]` returns the byte at `0xC000` **[tested]**.
- An explicit bank is for ROM, cartridge RAM, and Game Boy Color VRAM or WRAM. A banked slice cannot include the last byte of its region **[tested]**; read that byte singly.
- Without a bank, a write below `0x8000` is a command to the cartridge chip, not a ROM edit.
- Multi-byte values vary in byte order, and scores or money are often BCD: use `pyboy.utils.bcd_to_dec(value, byte_width, byteorder)`.
- To find an address: `scan_memory(value, start_addr=0xC000, end_addr=0xDFFF)`, change the value in game, then `rescan_memory(new, DynamicComparisonType.MATCH)`; repeat until few remain. `end_addr` is inclusive.

Screen:

- `screen.ndarray` (144, 160, 4, RGBA) and `screen.image` are **live views**. Call `.copy()` on anything you keep.
- They hold the last *rendered* frame. After `tick(n, False)` they are stale; render the last frame before a screenshot.

Axis order differs:

| Source | Order |
| --- | --- |
| `tilemap[x, y]` | column, row |
| `game_area()[y, x]` | row, column |
| `search_for_identifiers()` | `[row, column]` pairs |
| `game_wrapper.shape` | width, height |

`game_area()` is `uint32` with tile IDs up to 383 (767 on Color), so it does not fit `uint8` without a `game_area_mapping`.

## Hooks

Use `hook_register(bank, addr, callback, context)` to act at an exact instruction, or to catch an event that polling between ticks would miss. With a `.sym` file next to the ROM, use `hook_register(None, "Label", ...)`.

- Hook only the first byte of a real instruction. PyBoy replaces that byte in ROM, so hooking data corrupts what the game reads.
- **Exceptions in a callback are printed and swallowed**; `tick` still returns `True` **[tested]**. Store the error or result in `context` and check it after `tick`.
- Keep callbacks small: record values, then act after `tick` returns.
- `register_file` is meaningful only inside a hook, because `tick` stops at no particular instruction.
- One hook per address; a second raises `ValueError`.

## Battery saves and shutdown

- With a path-based ROM, PyBoy automatically loads `<rom>.ram` and `<rom>.rtc`, and `stop()` **writes them** for battery cartridges. Leaving a `with PyBoy(...)` block does the same.
- For experiments, end with `pyboy.stop(save=False)` in a `finally`. Otherwise runs overwrite the player's save, and later runs start from a different state.
- Before a fresh-start experiment, check that no `.ram` file sits beside the ROM.
- A battery ROM opened from a file object needs `stop(save=False)` or an explicit `ram_file=`.
- Back up save files before upgrading PyBoy.

## Speed

Apply in this order, measuring on the real game:

1. Larger `tick` counts with rendering off.
2. `sound_emulated=False`.
3. Several instances in parallel.
4. `fast_mode=True`: a large gain, with less accurate timing and no sound or serial. Confirm that the behaviour you depend on still holds before committing to it.

`PyBoy` objects cannot be pickled. Give each worker process its own instance, created in the worker, and send it state `bytes`:

```python
import multiprocessing as mp

_pyboy = _state = None


def init_worker(rom, state):
    global _pyboy, _state
    _pyboy, _state = make(rom), state


def attempt(wait):
    restore(_pyboy, _state)
    if wait:
        _pyboy.tick(wait, False, False)
    step(_pyboy, "a")
    return wait, _pyboy.memory[0xD000]  # replace with the result you need


def search(rom, state, waits, workers):
    ctx = mp.get_context("spawn")
    with ctx.Pool(workers, initializer=init_worker, initargs=(rom, state)) as pool:
        yield from pool.imap_unordered(attempt, waits)
```

Call `search` under `if __name__ == "__main__":`. Give workers disjoint `waits`, or they repeat each other's attempts.

## RL environments

The docs' Gymnasium example is a sketch to adapt. Fix these when copying it:

- It sets `done = game_wrapper.game_over` without calling it. On most wrappers `game_over` is a method, so `done` is always truthy. Check the wrapper you have: some expose a plain attribute, and some do not implement it and raise `NotImplementedError`. Otherwise define termination from RAM.
- It presses for one frame and ticks one frame. Use a `step` with a longer hold and more frames per action.
- Its `uint8` observation space of shape (16, 20) does not match an unmapped `uint32` `game_area()`, or games whose area is another shape.
- Its `reset` ignores `seed`.

Structure:

- `reset(seed, options)`: call `super().reset(seed=seed)`, restore a `bytes` state, then wait a random number of frames drawn from `self.np_random`.
- `step(action)`: one settled button step, then build the observation as a copy.
- Report time limits as `truncated` and real endings as `terminated`.
- Compute rewards from RAM changes since the previous step, and re-read the baseline in `reset`.
- `close()`: `pyboy.stop(save=False)`.
- Pass a ROM path to the constructor and create `PyBoy` inside it, so vectorised workers each build their own.
- Run `gymnasium.utils.env_checker.check_env` before training, and watch a few episodes in an `SDL2` window at speed 1.

## Game wrappers

`pyboy.game_wrapper` is chosen from the cartridge title. Supported games get a specific wrapper; every other game gets a generic one with `game_area()` over the whole tile map.

- Check for a specific wrapper before hunting for addresses: `print(type(pyboy.game_wrapper), pyboy.game_wrapper)`, then read its docstrings.
- Wrappers differ in which state, `start_game` options and collision data they offer. Verify a method on the wrapper you have rather than assuming it from another game.
- With a specific wrapper, call `start_game()` once, right after construction. It navigates the menus and stores a state that `reset_game()` returns to. An existing `.ram` save can change those menus and break it.
- With the generic wrapper, script the menus with `step`, then keep your own `snapshot`. Crop the area with `game_area_dimensions(x, y, width, height, follow_scrolling)`. If `game_area()` was already read this tick, the new crop applies only after the next `tick` **[tested]**.
- Simplify tiles for learning with `game_area_mapping(mapping, sprite_offset)`; some wrappers ship ready-made mappings.
- Wrapper setters write state directly. Use them to build test scenarios, and keep those runs apart from results earned through play.
- Keep game-specific addresses, tile IDs and timings in one module per game, separate from the emulator helpers.

## Project hygiene

- Manage the project with **uv**, not pip: `uv init`, `uv add pyboy`, and `uv run script.py`. Commit `uv.lock`, which pins the exact PyBoy version; upgrade on purpose with `uv lock --upgrade-package pyboy`, then `uv sync`.
- Keep commercial ROMs out of git. States and battery saves can contain game data, so ignore them too: `*.gb`, `*.gbc`, `*.ram`, `*.rtc`, `*.state`.
- Take the ROM path from an argument or environment variable, and assert `pyboy.cartridge_title` at startup.

## Before calling a script done

- [ ] Every save and load happens when settled.
- [ ] Repeated attempts vary something, and the variation is recorded.
- [ ] A reported result replays in a fresh instance.
- [ ] Kept frames are copies, taken from a rendered tick.
- [ ] Every wait has a frame limit.
- [ ] Every exit path reaches `stop(save=False)`, unless saving is intended.

## Looking things up

Prefer the installed version's docstrings (`help(PyBoy.tick)`) to memory. Full docs: https://docs.pyboy.dk. Hardware reference: https://gbdev.io/pandocs/.
