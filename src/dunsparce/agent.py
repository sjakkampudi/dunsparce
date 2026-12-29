"""Let a model play from the bedroom to Oak's lab, and record what it did."""

import io
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from PIL import Image
from pydantic_ai import Agent, UsageLimits
from pydantic_ai.exceptions import AgentRunError, UsageLimitExceeded
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelResponse,
    TextPart,
    ToolCallPart,
)
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModelSettings
from pydantic_ai.usage import RunUsage

from dunsparce import red_memory
from dunsparce.emulator import Emulator
from dunsparce.journal import Journal
from dunsparce.red_text import play_out, settle
from dunsparce.red_view import describe_screen, map_name
from dunsparce.starter import OAKS_LAB, position
from dunsparce.tools import emulator_tools
from dunsparce.tools import view as tool_view
from dunsparce.viewer import FRAME_MS

DEFAULT_MODEL = "anthropic:claude-haiku-5-5"  # cheap, for integration and testing

View = Literal["text", "screen"]

INSTRUCTIONS = """\
You are playing Pokémon Red on a Game Boy. Act only through your tools.
Nobody is watching or able to help, so don't stop to ask. If you're stuck, try something
you haven't done yet. Replying without using a tool ends the run.
Look at the result of each action before deciding what to do next. If a move changes
nothing, something is in the way: try another direction. Dialogue advances with A or B.
Before each action, say in one short sentence what you see and what you are trying.
Keep playing until you reach the goal. The run stops by itself when you do."""

TEXT_VIEW = """
You see the game as text. In the overworld it is a map of the squares around you:
@ you, . walkable, # blocked, D door, stairs or exit,
N person, P Pokémon, O object, S sign. Face any of these four and press A.
Each character is one step. Up is towards the top, and x grows right, y grows down.
Step onto a D to use it. If you are standing on one and still here, it is an exit in the
edge of the room: walk into that edge.
More of the area appears as you move. Take a screenshot only if the text is unclear.
Dialogue, battle messages and scripted scenes play by themselves, and you get everything
that was said. You are only asked when there is something to decide, so never press A or B
just to get through text. In a battle, choose the menu item you want."""

EXPLORE = """
Be curious, and have fun! If something fails twice, stop repeating it: the game is telling
you that you need something else first. Talk to people, read signs and go into buildings
you haven't visited. Prefer what you haven't seen yet."""

NUDGE = """\
Nobody is here to answer or help, so the run only continues if you act. What you tried did
not work, so try something different that you have not done yet."""

GOAL = """\
You are in your bedroom at the start of a new game. Get inside Professor Oak's lab."""


@dataclass
class Result:
    reached: bool
    reason: str
    usage: RunUsage
    messages: list[ModelMessage] = field(repr=False)
    screens: list[bytes] = field(repr=False)
    maps: list[str] = field(repr=False)
    view: View
    explore: bool = False
    nudges: int = 0  # how many were used
    journal: list[dict[str, Any]] | None = None


def in_lab(emulator: Emulator) -> bool:
    return position(emulator).map_id == OAKS_LAB


async def play_to_lab(
    emulator: Emulator,
    model: Model | str,
    *,
    view: View = "text",
    max_steps: int = 100,
    max_cost: Decimal = Decimal(1),
    explore: bool = False,
    nudges: int = 0,
    log: Callable[[str], None] = print,
) -> Result:
    """Run the agent until the game's memory says it is in the lab. The model's own claim
    of success is ignored. The "text" view is built from game memory; "screen" is pixels.

    `explore` encourages curiosity and points out repeats. `nudges` is how many times to
    ask the model to go on when it replies without acting, which otherwise ends the run."""
    emulator.describe = describe_screen if view == "text" else None
    emulator.settle = settle
    emulator.play_out = play_out if view == "text" else None
    emulator.journal = Journal(remarks=explore) if view == "text" else None
    if emulator.journal:
        emulator.journal.look(emulator.pyboy)
    nudged = 0
    emulator.scene = lambda pyboy: red_memory.position(pyboy).map_id
    agent = Agent(
        model,
        deps_type=Emulator,
        instructions=INSTRUCTIONS
        + (TEXT_VIEW if view == "text" else "")
        + (EXPLORE if explore else ""),
        toolsets=[emulator_tools],
        # Other providers ignore the anthropic_ setting.
        model_settings=AnthropicModelSettings(anthropic_cache=True, max_tokens=8192),
    )
    limits = UsageLimits(request_limit=max_steps, cost_limit=max_cost)
    messages: list[ModelMessage] = []
    screens: list[bytes] = []
    maps: list[str] = []
    reason = "the model stopped playing"
    prompt = [GOAL, tool_view(emulator)]
    async with agent.iter(prompt, deps=emulator, usage_limits=limits) as run:
        try:
            async for node in run:
                if Agent.is_model_request_node(node):
                    messages.append(node.request)
                    screens.append(emulator.screenshot())
                    maps.append(map_name(position(emulator).map_id))
                    if in_lab(emulator):
                        reason = "reached the lab"
                        break
                elif Agent.is_call_tools_node(node):
                    messages.append(node.model_response)
                    if emulator.journal:
                        emulator.journal.turn += 1
                    log(describe(node.model_response, run.usage.requests))
                    if nudged < nudges and not node.model_response.tool_calls:
                        nudged += 1
                        run.enqueue(nudge(emulator))
        except UsageLimitExceeded as error:
            reason = str(error)
        except AgentRunError as error:
            if not any(isinstance(message, ModelResponse) for message in messages):
                raise  # never got going: a bad key or model name
            reason = f"stopped by an error: {error}"
        return Result(
            in_lab(emulator),
            reason,
            run.usage,
            messages,
            screens,
            maps,
            view,
            explore,
            nudged,
            emulator.journal.entries if emulator.journal else None,
        )


def nudge(emulator: Emulator) -> str:
    here = position(emulator).map_id
    journal = emulator.journal
    doors = journal.unopened(here) if journal and journal.remarks else None
    return " ".join(filter(None, [NUDGE, doors]))


def describe(response: ModelResponse, step: int) -> str:
    parts = []
    for part in response.parts:
        if isinstance(part, TextPart):
            parts.append(part.content.strip())
        elif isinstance(part, ToolCallPart):
            parts.append(f"-> {part.tool_name} {part.args_as_json_str()}")
    return f"[{step}] " + "\n    ".join(parts)


def save_run(result: Result, folder: Path) -> None:
    """Write the full conversation, and a GIF with the screen after each step."""
    folder.mkdir(parents=True)
    (folder / "messages.json").write_bytes(
        ModelMessagesTypeAdapter.dump_json(result.messages, indent=2)
    )
    details = {
        "goal": GOAL,
        "view": result.view,
        "explore": result.explore,
        "nudges": result.nudges,
        "reached": result.reached,
        "reason": result.reason,
        "maps": result.maps,  # where the player was in each screen
        "journal": result.journal,  # doors and text, by turn
    }
    (folder / "run.json").write_text(json.dumps(details, indent=2))
    first, *rest = [Image.open(io.BytesIO(png)) for png in result.screens]
    first.save(
        folder / "replay.gif", save_all=True, append_images=rest, duration=FRAME_MS
    )
