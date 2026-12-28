"""`model = "stub"`: a scripted model for running the whole LLM-agent path with no key.

It is built on Pydantic AI's function model. Each model request returns the next entry of
`[agent.stub] script` (a thought and one tool call), then the last entry repeats. Everything
else is the real `LLMAgent`: prompts, tool mapping, internal tools, history trimming, usage
accounting and tracing. The manifest records the model as `stub`, so a stub run is never
mistaken for a model run.

    [agent.stub]
    price = 0.0005            # USD per request, or "none" for an unpriced model
    [[agent.stub.script]]
    thought = "I am in my bedroom; the stairs are at the top right."
    tool = "press_buttons"
    args = { buttons = ["RIGHT", "UP"] }
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic_ai import messages as m
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.usage import RequestUsage

IMAGE_TOKENS = 300  # a rough stand-in for one 480x432 screenshot


def build_stub(
    options: Mapping[str, Any],
) -> tuple[FunctionModel, Callable[[m.ModelResponse], Decimal | None], bool, dict[str, int]]:
    """Return the model, its price function, whether it reports cost, and its mutable
    position in the script (saved and restored with the agent)."""
    unknown = set(options) - {"script", "price"}
    if unknown:
        raise ValueError(f"agent.stub: unknown keys {sorted(unknown)}; expected script, price")
    script = _script(options.get("script"))
    price = _price(options.get("price", 0))

    position = {"next": 0}

    def respond(messages: list[m.ModelMessage], info: AgentInfo) -> m.ModelResponse:
        entry = script[min(position["next"], len(script) - 1)]
        position["next"] += 1
        parts: list[m.ModelResponsePart] = []
        if entry.get("thought"):
            parts.append(m.TextPart(content=entry["thought"]))
        if entry.get("tool"):
            parts.append(
                m.ToolCallPart(
                    tool_name=entry["tool"],
                    args=dict(entry.get("args", {})),
                    tool_call_id=f"stub-{position['next']}",
                )
            )
        return m.ModelResponse(
            parts=parts,
            usage=RequestUsage(
                input_tokens=_estimate_input(messages, info),
                output_tokens=len(entry.get("thought", "")) // 4 + 20,
            ),
            model_name="stub",
        )

    def cost(response: m.ModelResponse) -> Decimal | None:
        return price

    return FunctionModel(respond, model_name="stub"), cost, price is not None, position


def _script(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, Sequence) or isinstance(value, str) or not value:
        raise ValueError("agent.stub.script must list at least one entry")
    entries = []
    for i, entry in enumerate(value):
        if not isinstance(entry, Mapping):
            raise TypeError(f"agent.stub.script[{i}] must be a table")
        unknown = set(entry) - {"thought", "tool", "args"}
        if unknown:
            raise ValueError(f"agent.stub.script[{i}] has unknown keys {sorted(unknown)}")
        if not entry.get("thought") and not entry.get("tool"):
            raise ValueError(f"agent.stub.script[{i}] needs a thought, a tool, or both")
        entries.append(dict(entry))
    return entries


def _price(value: Any) -> Decimal | None:
    if isinstance(value, str) and value.lower() == "none":
        return None
    try:
        price = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError(f"agent.stub.price must be a number or 'none', not {value!r}") from exc
    if price < 0:
        raise ValueError("agent.stub.price must not be negative")
    return price


def _estimate_input(messages: list[m.ModelMessage], info: AgentInfo) -> int:
    """Deterministic token counts: about four characters a token, plus a fixed cost per image."""
    chars, images = 0, 0
    for message in messages:
        for part in message.parts:
            content = getattr(part, "content", "")
            items = content if isinstance(content, list) else [content]
            for item in items:
                if isinstance(item, m.BinaryContent):
                    images += 1
                elif isinstance(item, str):
                    chars += len(item)
    chars += sum(len(t.description or "") + 40 for t in info.function_tools)
    return chars // 4 + images * IMAGE_TOKENS
