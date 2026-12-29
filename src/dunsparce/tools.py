"""Pydantic AI toolsets. Pass an Emulator as the agent's deps:

    agent = Agent(model, deps_type=Emulator, toolsets=[emulator_tools, red_tools])
    agent.run_sync("...", deps=emulator)

`emulator_tools` works with any game.
`red_text_tools` reads Pokémon Red's dialogue as text, to go with the text view.
`red_tools` reads Pokémon Red's memory, so leave it out for pixel-only runs.

Tools are async so they run on the event loop's thread, and sequential so that
parallel tool calls cannot interleave inputs: a PyBoy instance is not thread-safe.
Every tool that changes the game returns a view of it, which saves a model call per move.
The view is a screenshot, or text if `emulator.describe` is set.
"""

import io
from typing import Annotated

from PIL import Image
from pydantic import Field
from pydantic_ai import BinaryContent, FunctionToolset, ModelRetry, RunContext

from dunsparce import red_text
from dunsparce.emulator import Button, Emulator
from dunsparce.pokemon_red import GameState, read_state
from dunsparce.red_view import screen_text

emulator_tools = FunctionToolset[Emulator](sequential=True, max_retries=3)
red_text_tools = FunctionToolset[Emulator](sequential=True, max_retries=3)
red_tools = FunctionToolset[Emulator](sequential=True, max_retries=3)

SCREEN_SCALE = 3  # 160x144 pixels is small for a vision model to read


def view(emulator: Emulator) -> str | BinaryContent:
    if emulator.describe:
        return emulator.describe(emulator.pyboy)
    return enlarged_screenshot(emulator)


def enlarged_screenshot(emulator: Emulator) -> BinaryContent:
    screen = Image.open(io.BytesIO(emulator.screenshot()))
    size = (screen.width * SCREEN_SCALE, screen.height * SCREEN_SCALE)
    buffer = io.BytesIO()
    screen.resize(size, Image.Resampling.NEAREST).save(buffer, format="PNG")
    return BinaryContent(buffer.getvalue(), media_type="image/png")


@emulator_tools.tool
async def press_buttons(
    ctx: RunContext[Emulator],
    buttons: Annotated[list[Button], Field(min_length=1, max_length=20)],
) -> list[str | BinaryContent]:
    """Press buttons one after another, releasing each before the next, then see the
    screen. In the overworld, one press of a direction moves one tile, or only turns
    the player if they were facing another way."""
    for count, button in enumerate(buttons, 1):
        was_open = ctx.deps.dialogue_open
        ctx.deps.press_and_load(button)
        if ctx.deps.dialogue_open and not was_open and count < len(buttons):
            # The rest were chosen without knowing about this text.
            pressed = ", ".join(buttons[:count])
            note = f"Pressed {pressed}, then stopped because text appeared"
            return [note, view(ctx.deps)]
    return [f"Pressed {', '.join(buttons)}", view(ctx.deps)]


@emulator_tools.tool
async def wait(
    ctx: RunContext[Emulator], frames: Annotated[int, Field(ge=1, le=600)]
) -> list[str | BinaryContent]:
    """Let the game run without input, then see the screen. 60 frames is one second."""
    ctx.deps.wait(frames)
    ctx.deps.settle_text()
    return [f"Waited {frames} frames", view(ctx.deps)]


@emulator_tools.tool
async def screenshot(ctx: RunContext[Emulator]) -> BinaryContent:
    """See the current screen as an image."""
    return enlarged_screenshot(ctx.deps)


@emulator_tools.tool
async def save_state(ctx: RunContext[Emulator], slot: str) -> str:
    """Save the exact emulator state under a name, for this run only."""
    ctx.deps.slots[slot] = ctx.deps.snapshot()
    return f"Saved {slot!r}"


@emulator_tools.tool
async def load_state(ctx: RunContext[Emulator], slot: str) -> list[str | BinaryContent]:
    """Return to a saved state and see the screen. The same inputs afterwards give the same result,
    so vary the timing to get a different random outcome."""
    if slot not in ctx.deps.slots:
        raise ModelRetry(f"No state {slot!r}. Saved: {sorted(ctx.deps.slots)}")
    ctx.deps.restore(ctx.deps.slots[slot])
    return [f"Loaded {slot!r}", view(ctx.deps)]


@red_text_tools.tool
async def read_dialogue(ctx: RunContext[Emulator]) -> list[str | BinaryContent]:
    """When text is on screen, page through all of it and get every line at once. Stops
    when the text closes or there is a choice to make, which is left for you."""
    if screen_text(ctx.deps.pyboy) is None:
        raise ModelRetry("There is no text on screen. Talk to someone with A first.")
    return [f"Dialogue:\n{red_text.read_dialogue(ctx.deps)}", view(ctx.deps)]


@red_tools.tool
async def read_game_state(ctx: RunContext[Emulator]) -> GameState:
    """Read map, position, battle flag and party from the game's memory."""
    return read_state(ctx.deps.pyboy)
