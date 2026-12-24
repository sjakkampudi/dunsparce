"""Pydantic AI toolsets. Pass an Emulator as the agent's deps:

    agent = Agent(model, deps_type=Emulator, toolsets=[emulator_tools, red_tools])
    agent.run_sync("...", deps=emulator)

`emulator_tools` works with any game and shows only what a player sees.
`red_tools` reads Pokémon Red's memory, so leave it out for screenshot-only runs.

Tools are async so they run on the event loop's thread, and sequential so that
parallel tool calls cannot interleave inputs: a PyBoy instance is not thread-safe.
"""

from typing import Annotated

from pydantic import Field
from pydantic_ai import BinaryContent, FunctionToolset, ModelRetry, RunContext

from dunsparce.emulator import Button, Emulator
from dunsparce.pokemon_red import GameState, read_state

emulator_tools = FunctionToolset[Emulator](sequential=True, max_retries=3)
red_tools = FunctionToolset[Emulator](sequential=True, max_retries=3)


@emulator_tools.tool
async def press_buttons(
    ctx: RunContext[Emulator],
    buttons: Annotated[list[Button], Field(min_length=1, max_length=20)],
) -> str:
    """Press buttons one after another, releasing each before the next."""
    for button in buttons:
        ctx.deps.press(button)
    return f"Pressed {', '.join(buttons)}"


@emulator_tools.tool
async def wait(
    ctx: RunContext[Emulator], frames: Annotated[int, Field(ge=1, le=600)]
) -> str:
    """Let the game run without input. 60 frames is about one second."""
    ctx.deps.wait(frames)
    return f"Waited {frames} frames"


@emulator_tools.tool
async def screenshot(ctx: RunContext[Emulator]) -> BinaryContent:
    """See the current screen."""
    return BinaryContent(ctx.deps.screenshot(), media_type="image/png")


@emulator_tools.tool
async def save_state(ctx: RunContext[Emulator], slot: str) -> str:
    """Save the exact emulator state under a name, for this run only."""
    ctx.deps.slots[slot] = ctx.deps.snapshot()
    return f"Saved {slot!r}"


@emulator_tools.tool
async def load_state(ctx: RunContext[Emulator], slot: str) -> str:
    """Return to a saved state. The same inputs afterwards give the same result,
    so vary the timing to get a different random outcome."""
    if slot not in ctx.deps.slots:
        raise ModelRetry(f"No state {slot!r}. Saved: {sorted(ctx.deps.slots)}")
    ctx.deps.restore(ctx.deps.slots[slot])
    return f"Loaded {slot!r}"


@red_tools.tool
async def read_game_state(ctx: RunContext[Emulator]) -> GameState:
    """Read map, position, battle flag and party from the game's memory."""
    return read_state(ctx.deps.pyboy)
