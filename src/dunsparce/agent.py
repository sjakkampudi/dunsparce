"""Let a model play from the bedroom to Oak's lab, and record what it did."""

import io
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

from PIL import Image
from pydantic_ai import Agent, BinaryContent, UsageLimits
from pydantic_ai.exceptions import AgentRunError, UsageLimitExceeded
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModelSettings
from pydantic_ai.usage import RunUsage

from dunsparce.emulator import Emulator
from dunsparce.pokemon_red import CURRENT_MAP
from dunsparce.starter import OAKS_LAB
from dunsparce.tools import emulator_tools, red_tools

DEFAULT_MODEL = "anthropic:claude-sonnet-5-6"

INSTRUCTIONS = """\
You are playing Pokémon Red on a Game Boy. Act only through your tools.
Look at each screen before deciding what to do. If a move does not change the screen,
something is in the way: try another direction. Dialogue advances with A or B.
Before each action, say in one short sentence what you see and what you are trying.
Keep playing until you reach the goal. The run stops by itself when you do."""

GOAL = """\
You are in your bedroom at the start of a new game. Get inside Professor Oak's lab."""


@dataclass
class Result:
    reached: bool
    reason: str
    usage: RunUsage
    messages: list[ModelMessage] = field(repr=False)


def in_lab(emulator: Emulator) -> bool:
    return emulator.pyboy.memory[CURRENT_MAP] == OAKS_LAB


async def play_to_lab(
    emulator: Emulator,
    model: Model | str,
    *,
    ram: bool = False,
    max_steps: int = 100,
    max_cost: Decimal = Decimal(1),
    log: Callable[[str], None] = print,
) -> Result:
    """Run the agent until the game's memory says it is in the lab. The model's own claim
    of success is ignored. `ram` also gives it the memory-reading tools."""
    agent = Agent(
        model,
        deps_type=Emulator,
        instructions=INSTRUCTIONS,
        toolsets=[emulator_tools, red_tools] if ram else [emulator_tools],
        # Other providers ignore the anthropic_ setting.
        model_settings=AnthropicModelSettings(anthropic_cache=True, max_tokens=8192),
    )
    limits = UsageLimits(request_limit=max_steps, cost_limit=max_cost)
    messages: list[ModelMessage] = []
    reason = "the model stopped playing"
    async with agent.iter(GOAL, deps=emulator, usage_limits=limits) as run:
        try:
            async for node in run:
                if Agent.is_model_request_node(node):
                    messages.append(node.request)
                    if in_lab(emulator):
                        reason = "reached the lab"
                        break
                elif Agent.is_call_tools_node(node):
                    messages.append(node.model_response)
                    log(describe(node.model_response, run.usage.requests))
        except UsageLimitExceeded as error:
            reason = str(error)
        except AgentRunError as error:
            if not any(isinstance(message, ModelResponse) for message in messages):
                raise  # never got going: a bad key or model name
            reason = f"stopped by an error: {error}"
        return Result(in_lab(emulator), reason, run.usage, messages)


def describe(response: ModelResponse, step: int) -> str:
    parts = []
    for part in response.parts:
        if isinstance(part, TextPart):
            parts.append(part.content.strip())
        elif isinstance(part, ToolCallPart):
            parts.append(f"-> {part.tool_name} {part.args_as_json_str()}")
    return f"[{step}] " + "\n    ".join(parts)


def save_run(result: Result, folder: Path) -> None:
    """Write the full conversation, and a GIF of every screen the model saw."""
    folder.mkdir(parents=True)
    (folder / "messages.json").write_bytes(
        ModelMessagesTypeAdapter.dump_json(result.messages, indent=2)
    )
    screens = [
        Image.open(io.BytesIO(item.data))
        for message in result.messages
        for part in message.parts
        if isinstance(part, ToolReturnPart)
        for item in part.content_items()
        if isinstance(item, BinaryContent)
    ]
    if screens:
        screens[0].save(
            folder / "replay.gif",
            save_all=True,
            append_images=screens[1:],
            duration=400,
        )
