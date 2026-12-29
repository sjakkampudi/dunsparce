"""The LLM agent, driven by Pydantic AI's function and test models. No network, no key."""

from __future__ import annotations

import ast
import json
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic_ai import exceptions as pai_errors
from pydantic_ai import messages as m
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.usage import RequestUsage

from dunsparce.actions.controller import ControllerActions
from dunsparce.agents.llm import IMAGE_STUB, LLMAgent, _response_price
from dunsparce.core.resources import Resource, ResourceCatalog
from dunsparce.core.types import AgentContext, AgentError, Observation, Part
from dunsparce.testing.fake import BUTTONS

SRC = Path(__file__).resolve().parents[2] / "src" / "dunsparce"


def resource(rid: str, body: str = "body text") -> Resource:
    return Resource(
        rid, f"{rid} title", f"{rid} summary", "knowledge", "generic", "1", body, "h", Path(rid)
    )


CATALOG = ResourceCatalog(
    pinned=(resource("pinned/doc", "PINNED BODY"),), catalog=(resource("extra/doc", "EXTRA BODY"),)
)


def obs(step: int, error: str | None = None) -> Observation:
    png = f"png-{step}".encode()
    return Observation(
        step=step,
        frame=step * 10,
        parts={"screen": Part("image", png, "human", "screen")},
        last_action_error=error,
    )


def respond(*parts: m.ModelResponsePart, tokens: tuple[int, int] = (100, 10)) -> m.ModelResponse:
    return m.ModelResponse(
        parts=list(parts), usage=RequestUsage(input_tokens=tokens[0], output_tokens=tokens[1])
    )


def call(tool: str, args: dict, n: int = 1) -> m.ToolCallPart:
    return m.ToolCallPart(tool_name=tool, args=args, tool_call_id=f"c{n}-{tool}")


PRESS_A = call("press_buttons", {"buttons": ["A"]})


class Scripted:
    """A function model that replays responses and records every request it receives."""

    def __init__(
        self, *responses: m.ModelResponse | Exception | Callable[[], m.ModelResponse]
    ) -> None:
        self.responses = list(responses)
        self.requests: list[list[m.ModelMessage]] = []

    def __call__(self, messages: list[m.ModelMessage], info: AgentInfo) -> m.ModelResponse:
        self.requests.append(messages)
        item = self.responses[min(len(self.requests) - 1, len(self.responses) - 1)]
        if isinstance(item, BaseException):
            raise item
        return item() if callable(item) else item


def make_agent(
    tmp_path: Path, script: Scripted, price: Decimal | None = Decimal("0.01"), **options
) -> LLMAgent:
    tmp_path.mkdir(parents=True, exist_ok=True)
    options.setdefault("notes", True)  # most of these tests exercise the notes
    agent = LLMAgent(model="anthropic:claude-haiku-5-5", **options)
    agent._model = FunctionModel(script, model_name="scripted")
    agent._price = lambda response: price
    agent.sleep = lambda seconds: None
    agent.setup(
        AgentContext(
            goal="Leave the house.",
            actions=ControllerActions(BUTTONS).specs(),
            observation_parts={},
            seed=0,
            workdir=tmp_path,
            resources=CATALOG,
        )
    )
    return agent


def texts(message: m.ModelMessage) -> str:
    out = []
    for part in message.parts:
        content = getattr(part, "content", "")
        for item in content if isinstance(content, list) else [content]:
            if isinstance(item, str):
                out.append(item)
    return "\n".join(out)


def image_count(messages: list[m.ModelMessage]) -> list[int]:
    """Images per observation request (requests that carry a user prompt)."""
    counts = []
    for message in messages:
        if isinstance(message, m.ModelRequest):
            for part in message.parts:
                if isinstance(part, m.UserPromptPart) and not isinstance(part.content, str):
                    counts.append(sum(isinstance(c, m.BinaryContent) for c in part.content))
    return counts


# -- one decision ------------------------------------------------------------------------------


def test_tool_call_becomes_the_action_and_text_the_thought(tmp_path: Path) -> None:
    script = Scripted(respond(m.TextPart(content="I see a bed. Pressing A."), PRESS_A))
    decision = make_agent(tmp_path, script).act(obs(0))
    assert decision.action.name == "press_buttons"
    assert decision.action.args == {"buttons": ["A"]}
    assert decision.thought == "I see a bed. Pressing A."
    assert decision.usage.requests == 1 and decision.usage.cost_usd == Decimal("0.01")


def test_string_arguments_are_parsed(tmp_path: Path) -> None:
    script = Scripted(
        respond(m.ToolCallPart(tool_name="wait", args='{"frames": 30}', tool_call_id="x"))
    )
    assert make_agent(tmp_path, script).act(obs(0)).action.args == {"frames": 30}


def test_system_prompt_has_goal_pinned_resource_and_catalog(tmp_path: Path) -> None:
    script = Scripted(respond(PRESS_A))
    make_agent(tmp_path, script).act(obs(0))
    first = script.requests[0][0]
    system = next(p.content for p in first.parts if isinstance(p, m.SystemPromptPart))
    assert "Leave the house." in system
    assert "PINNED BODY" in system
    assert "extra/doc: extra/doc title. extra/doc summary" in system
    assert "EXTRA BODY" not in system  # catalog bodies only on request
    assert "write one or two short sentences" in system


def test_explain_false_drops_the_request_for_a_thought(tmp_path: Path) -> None:
    script = Scripted(respond(PRESS_A))
    make_agent(tmp_path, script, explain=False).act(obs(0))
    system = next(
        p.content for p in script.requests[0][0].parts if isinstance(p, m.SystemPromptPart)
    )
    assert "write one or two short sentences" not in system


def test_internal_tools_then_action(tmp_path: Path) -> None:
    script = Scripted(
        respond(m.TextPart(content="Reading."), call("read_resource", {"id": "extra/doc"})),
        respond(call("update_notes", {"plan": "remember the stairs"}, 2)),
        respond(m.TextPart(content="Now acting."), call("press_buttons", {"buttons": ["UP"]}, 3)),
        respond(call("press_buttons", {"buttons": ["DOWN"]}, 4)),
    )
    agent = make_agent(tmp_path, script)
    decision = agent.act(obs(0))
    assert decision.action.args == {"buttons": ["UP"]}
    assert decision.thought == "Reading.\nNow acting."
    assert decision.info["resources_read"] == ["extra/doc"]
    assert decision.info["notes_updated"] is True
    assert decision.usage.requests == 3
    assert decision.usage.cost_usd == Decimal("0.03")
    assert decision.usage.input_tokens == 300
    # The resource body was returned to the model as the tool result.
    returned = [p for p in script.requests[1][-1].parts if isinstance(p, m.ToolReturnPart)]
    assert returned[0].content == "EXTRA BODY"
    # The notes appear in the next observation, and the action's result is reported.
    agent.act(obs(1))
    latest = script.requests[-1][-1]
    assert "remember the stairs" in texts(latest)
    assert any(
        isinstance(p, m.ToolReturnPart) and p.content.startswith("Done") for p in latest.parts
    )


def test_rejected_action_is_reported_to_the_model(tmp_path: Path) -> None:
    script = Scripted(respond(PRESS_A))
    agent = make_agent(tmp_path, script)
    agent.act(obs(0))
    agent.act(obs(1, error="unknown buttons ['Z']"))
    returns = [p for p in script.requests[-1][-1].parts if isinstance(p, m.ToolReturnPart)]
    assert returns[0].content == "Rejected: unknown buttons ['Z']"


def test_unknown_resource_is_an_error_result(tmp_path: Path) -> None:
    script = Scripted(respond(call("read_resource", {"id": "pinned/doc"})), respond(PRESS_A))
    decision = make_agent(tmp_path, script).act(obs(0))
    assert decision.info["internal_calls"][0]["error"].startswith("No such resource")


def test_malformed_output_is_reasked_once_then_returned_as_invalid(tmp_path: Path) -> None:
    script = Scripted(respond(m.TextPart(content="Hmm, thinking aloud.")))
    decision = make_agent(tmp_path, script).act(obs(0))
    assert len(script.requests) == 2  # one re-ask
    assert "No action tool was called" in texts(script.requests[1][-1])
    assert decision.action.name == "(no action)"
    assert decision.info["malformed"] == "no action tool was called"
    assert ControllerActions(BUTTONS).validate(decision.action) is not None


def test_unknown_tool_is_reasked_then_accepted(tmp_path: Path) -> None:
    script = Scripted(respond(call("jump", {})), respond(PRESS_A))
    decision = make_agent(tmp_path, script).act(obs(0))
    assert decision.action.name == "press_buttons"
    assert decision.info["reasked"] == "'jump' is not an available tool"


def test_too_many_internal_calls_forces_a_choice(tmp_path: Path) -> None:
    script = Scripted(respond(call("update_notes", {"plan": "x"})))
    decision = make_agent(tmp_path, script, max_internal_calls=2).act(obs(0))
    assert len(script.requests) == 4  # two internal calls, one re-ask, then give up
    assert decision.info["malformed"].startswith("too many reference and notes calls")


def test_only_the_first_action_is_taken(tmp_path: Path) -> None:
    script = Scripted(respond(PRESS_A, call("wait", {"frames": 5}, 2)))
    agent = make_agent(tmp_path, script)
    decision = agent.act(obs(0))
    assert decision.info["ignored_calls"] == ["wait"]
    agent.act(obs(1))
    returns = [p.content for p in script.requests[-1][-1].parts if isinstance(p, m.ToolReturnPart)]
    assert returns == [
        "Done. The screen below shows the result.",
        "Not run: only one action is taken per turn.",
    ]


# -- failures and cost --------------------------------------------------------------------------


def rate_limited() -> Exception:
    return pai_errors.ModelRateLimitError("scripted", "slow down")


def test_transient_errors_are_retried(tmp_path: Path) -> None:
    script = Scripted(rate_limited(), respond(PRESS_A))
    # Scripted repeats its last entry, so put the success after one failure only.
    agent = make_agent(tmp_path, script, api_retries=2)
    slept: list[float] = []
    agent.sleep = slept.append
    assert agent.act(obs(0)).action.name == "press_buttons"
    assert slept == [2.0]


def test_retries_run_out_then_agent_error(tmp_path: Path) -> None:
    script = Scripted(rate_limited())
    agent = make_agent(tmp_path, script, api_retries=2)
    with pytest.raises(AgentError, match="after 3 attempts"):
        agent.act(obs(0))
    assert len(script.requests) == 3


def test_permanent_errors_are_not_retried(tmp_path: Path) -> None:
    script = Scripted(pai_errors.ModelAuthenticationError("scripted", "bad key"))
    with pytest.raises(AgentError, match="bad key"):
        make_agent(tmp_path, script).act(obs(0))
    assert len(script.requests) == 1


def test_unpriced_model_reports_unknown_cost(tmp_path: Path) -> None:
    script = Scripted(respond(PRESS_A))
    decision = make_agent(tmp_path, script, price=None).act(obs(0))
    assert decision.usage.cost_usd is None  # unknown, never zero
    response = respond(PRESS_A)
    response.model_name = "no-such-model"
    assert _response_price(response) is None


def test_stub_model_counts_tokens_and_prices_per_request(tmp_path: Path) -> None:
    agent = LLMAgent(
        model="stub",
        stub={
            "price": 0.002,
            "script": [{"thought": "go", "tool": "press_buttons", "args": {"buttons": ["A"]}}],
        },
    )
    assert agent.reports_cost is True and agent.identity["model"] == "stub"
    agent.setup(AgentContext("g", ControllerActions(BUTTONS).specs(), {}, 0, tmp_path, CATALOG))
    decision = agent.act(obs(0))
    assert decision.usage.cost_usd == Decimal("0.002")
    assert decision.usage.input_tokens > 300  # text plus one image
    unpriced = LLMAgent(model="stub", stub={"price": "none", "script": [{"thought": "x"}]})
    assert unpriced.reports_cost is False


@pytest.mark.parametrize(
    "stub, message",
    [
        ({"script": []}, "at least one entry"),
        ({"script": [{"tool": "x", "argz": {}}]}, "unknown keys"),
        ({"script": [{"thought": "x"}], "price": "cheap"}, "a number or 'none'"),
        ({"script": [{"thought": "x"}], "prices": 1}, "unknown keys"),
    ],
)
def test_bad_stub_configuration(stub: dict, message: str) -> None:
    with pytest.raises((TypeError, ValueError), match=message):
        LLMAgent(model="stub", stub=stub)


def test_test_model_drives_the_agent(tmp_path: Path) -> None:
    # Pydantic AI's TestModel calls the tools it is offered with schema-valid arguments.
    agent = LLMAgent(model="anthropic:claude-haiku-5-5")
    agent._model = TestModel(call_tools=["wait"])
    agent._price = lambda response: Decimal(0)
    agent.setup(AgentContext("g", ControllerActions(BUTTONS).specs(), {}, 0, tmp_path, CATALOG))
    decision = agent.act(obs(0))
    assert decision.action.name == "wait"
    assert ControllerActions(BUTTONS).validate(decision.action) is None


def test_missing_key_fails_preflight(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    agent = LLMAgent(model="anthropic:claude-haiku-5-5")  # constructing needs no key
    with pytest.raises(AgentError, match="ANTHROPIC_API_KEY"):
        agent.preflight()


# -- context ------------------------------------------------------------------------------------


def comparable(messages: list[m.ModelMessage]) -> list:
    dumped = m.ModelMessagesTypeAdapter.dump_python(messages, mode="json")

    def strip(value):
        if isinstance(value, dict):
            return {
                k: strip(v) for k, v in value.items() if k not in ("timestamp", "request_timestamp")
            }
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value

    return strip(dumped)


def test_history_is_trimmed_in_blocks_and_the_prefix_stays_stable(tmp_path: Path) -> None:
    script = Scripted(respond(PRESS_A))
    agent = make_agent(tmp_path, script, history_turns=2, image_turns=2)
    for step in range(7):
        agent.act(obs(step))
    observation_turns = [len(image_count(r)) for r in script.requests]
    # Grows to 2x history_turns (4), cuts back to 2, grows again.
    assert observation_turns == [1, 2, 3, 4, 2, 3, 4]
    # Between cuts, each request starts with the previous request, byte for byte.
    for before, after in [(0, 1), (1, 2), (2, 3), (4, 5), (5, 6)]:
        earlier, later = comparable(script.requests[before]), comparable(script.requests[after])
        assert later[: len(earlier) - 1] == earlier[:-1]
    # After a cut the first message answers no dropped call.
    first = script.requests[4][0]
    assert not any(isinstance(p, m.ToolReturnPart) for p in first.parts)
    assert any(isinstance(p, m.SystemPromptPart) for p in first.parts)


def test_screenshots_are_dropped_in_blocks(tmp_path: Path) -> None:
    script = Scripted(respond(PRESS_A))
    agent = make_agent(tmp_path, script, history_turns=10, image_turns=2)
    for step in range(7):
        agent.act(obs(step))
    per_request = [image_count(r) for r in script.requests]
    # Up to 2 x image_turns (4) turns carry a screenshot, then all but the last 2 are stubbed.
    assert per_request[3] == [1, 1, 1, 1]
    assert per_request[4] == [0, 0, 0, 1, 1]
    assert per_request[6] == [0, 0, 0, 1, 1, 1, 1]
    assert IMAGE_STUB in texts(script.requests[-1][0])


def test_prefix_is_stable_between_screenshot_cuts(tmp_path: Path) -> None:
    script = Scripted(respond(PRESS_A))
    agent = make_agent(tmp_path, script, history_turns=10, image_turns=2)
    for step in range(7):
        agent.act(obs(step))
    for before, after in [(0, 1), (1, 2), (2, 3), (4, 5), (5, 6)]:
        earlier, later = comparable(script.requests[before]), comparable(script.requests[after])
        assert later[: len(earlier) - 1] == earlier[:-1]


def test_exchanges_are_logged_without_image_bytes(tmp_path: Path) -> None:
    script = Scripted(respond(call("update_notes", {"plan": "n"})), respond(PRESS_A, tokens=(5, 1)))
    make_agent(tmp_path, script).act(obs(0))
    lines = (tmp_path / "exchanges.jsonl").read_text().splitlines()
    assert len(lines) == 2  # one entry per model request
    entry = json.loads(lines[0])
    assert entry["step"] == 1 and entry["tools"][:2] == ["press_buttons", "wait"]
    assert "png-0" not in lines[0] and "image omitted from the log" in lines[0]
    assert entry["response"]["parts"][0]["tool_name"] == "update_notes"


def test_only_the_llm_modules_import_pydantic_ai() -> None:
    importers = set()
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            if any(n == "pydantic_ai" or n.startswith("pydantic_ai.") for n in names):
                importers.add(str(path.relative_to(SRC)))
    assert importers == {"agents/llm.py", "agents/llm_stub.py"}


class StaleThinkingBlockWarning(Warning):
    """Stands in for the provider's warning class, matched by name."""


def test_dropped_thinking_blocks_are_recorded_in_the_decision(tmp_path: Path) -> None:
    import warnings

    def warn_then_act() -> m.ModelResponse:
        warnings.warn(StaleThinkingBlockWarning("rejected a replayed thinking block"), stacklevel=1)
        return respond(PRESS_A)

    script = Scripted(warn_then_act)
    agent = make_agent(tmp_path, script)
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # it must not reach stderr: recorded, not re-raised
        decision = agent.act(obs(0))
    assert decision.info["thinking_dropped"] == 1
    assert decision.info["warnings"] == ["rejected a replayed thinking block"]
    # Each decision counts its own requests only.
    assert agent.act(obs(1)).info["thinking_dropped"] == 1


def test_other_warnings_pass_through(tmp_path: Path) -> None:
    import warnings

    def warn_then_act() -> m.ModelResponse:
        warnings.warn("something else", UserWarning, stacklevel=1)
        return respond(PRESS_A)

    agent = make_agent(tmp_path, Scripted(warn_then_act))
    with pytest.warns(UserWarning, match="something else"):
        decision = agent.act(obs(0))
    assert "thinking_dropped" not in decision.info


# -- save and load ------------------------------------------------------------------------------


def test_saved_agent_sends_the_same_next_request(tmp_path: Path) -> None:
    """Restore a saved agent into a fresh one: its next request is the one the original
    would have sent, notes, history, pending tool results and screenshot stubs included."""
    responses = [
        respond(call("update_notes", {"world": "stairs top right"})),
        respond(m.TextPart(content="up"), call("press_buttons", {"buttons": ["UP"]}, 2)),
        respond(call("press_buttons", {"buttons": ["A"]}, 3)),
    ]
    original_script = Scripted(*responses)
    original = make_agent(tmp_path / "a", original_script, history_turns=3, image_turns=1)
    for step in range(4):
        original.act(obs(step))
    saved = original.save()

    copy_script = Scripted(respond(PRESS_A))
    copy = make_agent(tmp_path / "b", copy_script, history_turns=3, image_turns=1)
    copy.load(saved)
    assert copy.notes["world"] == "stairs top right" and copy.step == 4

    original.act(obs(4))
    copy.act(obs(4))
    assert comparable(copy_script.requests[-1]) == comparable(original_script.requests[-1])


def test_save_during_a_decision_holds_the_last_complete_one(tmp_path: Path) -> None:
    script = Scripted(respond(PRESS_A), KeyboardInterrupt())
    agent = make_agent(tmp_path, script)
    agent.act(obs(0))
    after_first = agent.save()
    with pytest.raises(KeyboardInterrupt):
        agent.act(obs(1))  # Ctrl-C during the model call
    assert agent.save() == after_first


def test_stub_position_is_saved(tmp_path: Path) -> None:
    stub = {
        "price": 0,
        "script": [
            {"thought": "one", "tool": "wait", "args": {"frames": 1}},
            {"thought": "two", "tool": "wait", "args": {"frames": 2}},
            {"thought": "three", "tool": "wait", "args": {"frames": 3}},
        ],
    }
    ctx = AgentContext("g", ControllerActions(BUTTONS).specs(), {}, 0, tmp_path, CATALOG)
    first = LLMAgent(model="stub", stub=stub)
    first.setup(ctx)
    first.act(obs(0))
    first.act(obs(1))
    second = LLMAgent(model="stub", stub=stub)
    second.setup(ctx)
    second.load(first.save())
    assert second.act(obs(2)).thought == "three"


# -- notes ---------------------------------------------------------------------------------------


def test_notes_sections_update_independently(tmp_path: Path) -> None:
    script = Scripted(
        respond(call("update_notes", {"goal": "reach Pewter", "plan": "go north"})),
        respond(PRESS_A),
        respond(call("update_notes", {"plan": "find the gap by the sign"}, 2)),
        respond(PRESS_A),
    )
    agent = make_agent(tmp_path, script)
    first = agent.act(obs(0))
    assert first.info["notes_sections"] == ["goal", "plan"]
    second = agent.act(obs(1))
    assert second.info["notes_sections"] == ["plan"]
    assert agent.notes == {"goal": "reach Pewter", "plan": "find the gap by the sign", "world": ""}
    agent.act(obs(2))
    shown = texts(script.requests[-1][-1])
    assert "[goal] Long-term goal: reach Pewter" in shown
    assert "[plan] Short-term plan: find the gap by the sign" in shown
    assert "[world] What I know about the world: (empty)" in shown
    assert "last updated on turn 2" in shown


def test_notes_update_needs_a_section_and_is_cut(tmp_path: Path) -> None:
    script = Scripted(
        respond(call("update_notes", {"diary": "x"})),
        respond(call("update_notes", {"world": "y" * 50}, 2)),
        respond(PRESS_A),
    )
    agent = make_agent(tmp_path, script, notes_max_chars=10)
    decision = agent.act(obs(0))
    results = [
        p.content
        for r in script.requests[1:]
        for p in r[-1].parts
        if isinstance(p, m.ToolReturnPart)
    ]
    assert results[0].startswith("Nothing updated") and "diary" in results[0]
    assert "Cut to 10 characters: world" in results[1]
    assert agent.notes["world"] == "y" * 10
    assert decision.info["notes_sections"] == ["world"]


def test_nudge_after_configured_turns_without_an_update(tmp_path: Path) -> None:
    script = Scripted(respond(PRESS_A))
    agent = make_agent(tmp_path, script, notes_nudge_turns=3)
    nudged = []
    for step in range(5):
        nudged.append(agent.act(obs(step)).info.get("notes_nudged", False))
    assert nudged == [False, False, True, True, True]
    assert "You have not updated your notes for 3 turns" in texts(script.requests[2][-1])
    assert list(agent.memory["sections"]) == ["goal", "plan", "world"]
    assert agent.memory["nudge_turns"] == 3 and agent.memory["max_chars_per_section"] == 1000


def test_no_nudge_by_default_and_an_update_resets_it(tmp_path: Path) -> None:
    quiet = make_agent(tmp_path / "q", Scripted(respond(PRESS_A)))
    assert not any(quiet.act(obs(i)).info.get("notes_nudged") for i in range(12))

    script = Scripted(
        respond(PRESS_A),
        respond(PRESS_A),
        respond(call("update_notes", {"plan": "p"})),
        respond(PRESS_A),
    )
    agent = make_agent(tmp_path / "n", script, notes_nudge_turns=2)
    flags = [agent.act(obs(i)).info.get("notes_nudged", False) for i in range(5)]
    # Turns 2 and 3 are nudged; turn 3 updates the notes, so turn 4 is not, and turn 5,
    # two turns after the update, is again.
    assert flags == [False, True, True, False, True]
    assert agent.notes_updated_turn == 3


ROUTE_SECTIONS = {
    "goal": {"heading": "Long-term goal", "guidance": "where you are ultimately going."},
    "route": {
        "heading": "Route and obstacles",
        "guidance": "your next destination, the path you mean to take, and every spot where a "
        "move did not move you.",
    },
}


def test_custom_sections_shape_the_prompt_tool_and_notes(tmp_path: Path) -> None:
    script = Scripted(
        respond(call("update_notes", {"route": "tree north of the sign"})), respond(PRESS_A)
    )
    agent = make_agent(tmp_path, script, notes_sections=ROUTE_SECTIONS)
    agent.act(obs(0))
    system = next(
        p.content for p in script.requests[0][0].parts if isinstance(p, m.SystemPromptPart)
    )
    assert "You keep notes in 2 sections" in system
    assert "- route: your next destination, the path you mean to take" in system
    tool = next(t for t in agent.tools if t.name == "update_notes")
    assert list(tool.parameters_json_schema["properties"]) == ["goal", "route"]
    assert agent.notes == {"goal": "", "route": "tree north of the sign"}
    agent.act(obs(1))
    assert "[route] Route and obstacles: tree north of the sign" in texts(script.requests[-1][-1])
    assert agent.memory["sections"]["route"]["heading"] == "Route and obstacles"


def test_sections_survive_save_and_load(tmp_path: Path) -> None:
    script = Scripted(
        respond(call("update_notes", {"route": "ledge at the sign"})), respond(PRESS_A)
    )
    first = make_agent(tmp_path / "a", script, notes_sections=ROUTE_SECTIONS)
    first.act(obs(0))
    second = make_agent(tmp_path / "b", Scripted(respond(PRESS_A)), notes_sections=ROUTE_SECTIONS)
    second.load(first.save())
    assert second.notes == {"goal": "", "route": "ledge at the sign"}


@pytest.mark.parametrize(
    "sections, message",
    [
        ({}, "at least one section"),
        ({"my route": {"heading": "h", "guidance": "g"}}, "not a valid section name"),
        ({"route": {"heading": "h"}}, "exactly 'heading' and 'guidance'"),
        ({"route": "just text"}, "exactly 'heading' and 'guidance'"),
    ],
)
def test_bad_sections(sections: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        LLMAgent(model="stub", stub={"script": [{"thought": "x"}]}, notes_sections=sections)


def test_brock_experiment_asks_for_routing_notes(tmp_path: Path) -> None:
    import tomllib

    root = Path(__file__).resolve().parents[2]
    options = tomllib.loads((root / "experiments" / "red_brock_haiku_route.toml").read_text())[
        "agent"
    ]
    options.pop("type")
    agent = LLMAgent(**options)  # constructing needs no key
    assert list(agent.sections) == ["goal", "route", "world"]
    assert "which direction was blocked and by what" in agent.sections["route"]["guidance"]
    assert agent.notes_nudge_turns == 10


def test_notes_can_be_turned_off(tmp_path: Path) -> None:
    script = Scripted(respond(call("update_notes", {"plan": "x"})), respond(PRESS_A))
    agent = make_agent(tmp_path, script, notes=False)
    decision = agent.act(obs(0))
    system = next(
        p.content for p in script.requests[0][0].parts if isinstance(p, m.SystemPromptPart)
    )
    assert "notes" not in system.lower()
    assert "update_notes" not in [t.name for t in agent.tools]
    assert "Your notes" not in texts(script.requests[0][-1])
    # A call to the missing tool is treated like any unknown tool: re-asked, notes untouched.
    assert decision.info["reasked"] == "'update_notes' is not an available tool"
    assert decision.action.name == "press_buttons"
    assert agent.memory["type"] == "none"
    for step in range(1, 15):
        assert "notes_nudged" not in agent.act(obs(step)).info


def test_notes_off_makes_other_note_settings_inert(tmp_path: Path) -> None:
    script = Scripted(respond(PRESS_A))
    agent = make_agent(
        tmp_path, script, notes=False, notes_nudge_turns=2, notes_sections=ROUTE_SECTIONS
    )
    for step in range(5):
        assert "notes_nudged" not in agent.act(obs(step)).info
    assert "update_notes" not in [t.name for t in agent.tools]
    assert agent.memory["type"] == "none"


def test_notes_are_off_by_default(tmp_path: Path) -> None:
    agent = LLMAgent(model="stub", stub={"script": [{"thought": "x"}]})
    assert agent.notes_enabled is False
    assert agent.memory["type"] == "none"
    on = LLMAgent(model="stub", stub={"script": [{"thought": "x"}]}, notes=True)
    assert on.memory["type"] == "notes"
