"""The LLM agent: one model request at a time through Pydantic AI, with its own message list.

This module and `llm_stub.py` are the only ones that import `pydantic_ai`. The runner owns the
loop; this agent owns its prompt, context window, notes and retries of its own inference.

Per decision it builds a request (stable system prompt, then the kept history, then the new
observation with the notes), offers the environment's actions as tools plus two internal
tools (`read_resource`, `update_notes`), answers internal calls itself, and returns the first
action call as the `Decision`.
"""

from __future__ import annotations

import hashlib
import json
import time
import warnings
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic_ai import exceptions as pai_errors
from pydantic_ai import messages as m
from pydantic_ai import models
from pydantic_ai.direct import model_request_sync
from pydantic_ai.tools import ToolDefinition

from dunsparce.agents import navigation as navaid
from dunsparce.agents.navmap import NavMap, replace_maps
from dunsparce.core.navigation import NavState, position_line
from dunsparce.core.resources import ResourceCatalog
from dunsparce.core.types import (
    Action,
    ActionSpec,
    AgentContext,
    AgentError,
    Decision,
    Observation,
    Usage,
)

READ_RESOURCE = "read_resource"
UPDATE_NOTES = "update_notes"
DEFAULT_NOTE_SECTIONS: dict[str, dict[str, str]] = {
    "goal": {
        "heading": "Long-term goal",
        "guidance": "your long-term goal and the milestones on the way to it. Update it when "
        "you reach a milestone or learn what has to happen next.",
    },
    "plan": {
        "heading": "Short-term plan",
        "guidance": "what you are doing now and your next few steps. Update it when you start "
        "something new, finish it, or an approach has failed twice; write down what failed so "
        "you do not repeat it.",
    },
    "world": {
        "heading": "What I know about the world",
        "guidance": "lasting facts about places: where exits, paths, obstacles and people are, "
        "and where you have already been. Update it when you enter a new area or learn "
        "something about one.",
    },
}
IMAGE_STUB = "[screenshot from this turn omitted to save context]"
TRANSIENT = (
    pai_errors.ModelRateLimitError,
    pai_errors.ModelServerError,
    pai_errors.ModelOverloadedError,
    pai_errors.ModelConnectionError,
    pai_errors.ModelTimeoutError,
    pai_errors.ModelUnavailableError,
)


@dataclass
class Turn:
    """One decision's messages: the request that carried the observation, then the model's
    responses and the answers to its internal tool calls."""

    messages: list[m.ModelMessage]
    pending_calls: list[m.ToolCallPart] = field(default_factory=list)  # answered next turn
    action_call_id: str | None = None
    images_dropped: bool = False  # its screenshot has been replaced by a text stub
    walk: dict[str, Any] | None = None  # the move_to behind this turn's walk action


class LLMAgent:
    accepts = frozenset({"image", "text", "json"})

    def __init__(
        self,
        model: str,
        history_turns: int = 20,
        image_turns: int = 3,
        max_tokens: int = 8000,
        explain: bool = True,
        max_internal_calls: int = 3,
        notes_max_chars: int = 1000,
        notes_nudge_turns: int = 0,
        notes_sections: Mapping[str, Mapping[str, str]] | None = None,
        notes: bool = False,
        briefing: bool = False,
        api_retries: int = 2,
        retry_backoff_s: float = 2.0,
        stub: Mapping[str, Any] | None = None,
        navigation: Mapping[str, Any] | None = None,
    ) -> None:
        if history_turns < 1 or image_turns < 1 or max_internal_calls < 0:
            raise ValueError("need history_turns >= 1, image_turns >= 1, max_internal_calls >= 0")
        if image_turns > history_turns:
            raise ValueError("image_turns cannot exceed history_turns")
        self.model_name = model
        self.history_turns = history_turns
        self.image_turns = image_turns
        self.max_tokens = max_tokens
        self.explain = explain
        self.max_internal_calls = max_internal_calls
        if notes_max_chars < 1 or notes_nudge_turns < 0:
            raise ValueError("need notes_max_chars >= 1 and notes_nudge_turns >= 0")
        # notes = false makes the other notes options inert, so one experiment file can be run
        # with notes on and off by --set; assistance.memory records "none".
        self.notes_enabled = notes
        # Show the scenario's briefing after the goal: what a player knows at the start that
        # the screen does not show. Assembly refuses it for a scenario without one.
        self.briefing_enabled = briefing
        self.notes_max_chars = notes_max_chars  # per section
        self.notes_nudge_turns = notes_nudge_turns  # 0: never remind
        self.sections = _sections(
            DEFAULT_NOTE_SECTIONS if notes_sections is None else notes_sections
        )
        self.memory: dict[str, Any] = (  # recorded in the assistance block
            {
                "type": "notes",
                "sections": {name: dict(spec) for name, spec in self.sections.items()},
                "max_chars_per_section": notes_max_chars,
                "nudge_turns": notes_nudge_turns,
            }
            if notes
            else {"type": "none", "ignored_options": ["notes_nudge_turns", "notes_sections"]}
        )
        self.nav_options = navaid.parse_options(navigation)
        # Checked at assembly: the navigation aids read the privileged `nav` part.
        self.requires_parts: dict[str, str] = (
            {"nav": "agent.navigation"} if self.nav_options.any else {}
        )
        self.requires_actions: dict[str, str] = (
            {"walk": "agent.navigation.move_to (set actions.walk = true)"}
            if self.nav_options.move_to
            else {}
        )
        # Recorded with the actions in the assistance block: what the model calls in place of
        # the adapter's `walk`.
        self.extra_actions: list[dict[str, str]] = (
            [{"name": navaid.MOVE_TO, "level": "macro", "via": "walk"}]
            if self.nav_options.move_to
            else []
        )
        self.navigation: dict[str, Any] | None = (  # recorded in the assistance block
            self.nav_options.assistance() if self.nav_options.any else None
        )
        self.navmap: NavMap | None = None  # the learned map (map or move_to), per run
        self._nav: NavState | None = None  # this turn's navigation state
        if self.nav_options.map or self.nav_options.move_to:
            self.memory["learned_map"] = {
                "window": [self.nav_options.map_width, self.nav_options.map_height],
                "similarity": "exact kind",
                "min_evidence": self.nav_options.min_evidence,
                "shown": "newest turn only" if self.nav_options.map else "not shown",
            }
        self.api_retries = api_retries
        self.retry_backoff_s = retry_backoff_s
        self.sleep: Callable[[float], None] = time.sleep

        self._model: models.Model | None = None
        self._stub_position: dict[str, int] | None = None
        self._committed: bytes = b""  # the state after the last completed decision
        self._price: Callable[[m.ModelResponse], Decimal | None] = _response_price
        if model == "stub":
            from dunsparce.agents.llm_stub import build_stub

            self._model, self._price, self.reports_cost, self._stub_position = build_stub(
                stub or {}
            )
            self.identity: dict[str, str] = {"type": "llm", "model": "stub", "provider": "stub"}
        else:
            if stub:
                raise ValueError('[agent.stub] is only used with model = "stub"')
            provider, _, name = model.partition(":")
            if not name:
                raise ValueError(f"model must be 'provider:name' or 'stub', not {model!r}")
            self.reports_cost = True  # a price may still be unknown at run time: cost_unknown
            self.identity = {"type": "llm", "model": model, "provider": provider}

        self.ctx: AgentContext | None = None
        self.system_prompt = ""
        self.tools: list[ToolDefinition] = []
        self.action_names: set[str] = set()
        self.notes: dict[str, str] = dict.fromkeys(self.sections, "")
        self.notes_updated_turn = 0
        self.turns: list[Turn] = []
        self.step = 0
        self.exchanges_path: Path | None = None
        self._decision_notes: dict[str, Any] = {}
        self._nudged = False
        self._shown_navigation: dict[str, Any] = {}  # navigation text in this turn's message

    # -- lifecycle ------------------------------------------------------------------------------

    def preflight(self) -> None:
        """Build the model client before the run starts, so a missing key or unknown provider
        is a configuration error, not a failed first step."""
        if self._model is None:
            try:
                self._model = models.infer_model(self.model_name)
            except (pai_errors.UserError, ValueError, ImportError) as exc:
                raise AgentError(f"cannot use model {self.model_name!r}: {exc}") from exc

    def setup(self, ctx: AgentContext) -> None:
        self.preflight()
        self.ctx = ctx
        # With move_to the model routes through it; the adapter's walk is not offered directly.
        hidden = {"walk"} if self.nav_options.move_to else set()
        offered = [spec for spec in ctx.actions if spec.name not in hidden]
        self.action_names = {spec.name for spec in offered}
        self.max_walk = next(
            (
                s.parameters["properties"]["buttons"]["maxItems"]
                for s in ctx.actions
                if s.name == "walk"
            ),
            0,
        )
        self.tools = [_tool(spec) for spec in offered]
        if self.nav_options.move_to:
            self.tools.append(ToolDefinition(**navaid.move_to_tool()))
        self.tools += self._internal_tools(ctx.resources)
        self.system_prompt = self._system_prompt(ctx)
        self.notes = dict.fromkeys(self.sections, "")
        self.notes_updated_turn = 0
        self.turns = []
        self.step = 0
        self.exchanges_path = ctx.workdir / "exchanges.jsonl"
        if self.nav_options.map or self.nav_options.move_to:
            self.navmap = NavMap(self.nav_options.min_evidence)
        self._committed = self._serialize()

    def save(self) -> bytes | None:
        """The state after the last completed decision. A checkpoint taken while a decision
        is under way (Ctrl-C during a model call) therefore never holds half a decision; the
        requests of the unfinished decision are in exchanges.jsonl but not in the totals."""
        return self._committed

    def load(self, state: bytes) -> None:
        data = json.loads(state)
        if data.get("version") != 2:
            raise AgentError(f"unknown LLM agent state version {data.get('version')!r}")
        self.step = data["step"]
        self.notes = dict.fromkeys(self.sections, "") | data["notes"]
        self.notes_updated_turn = data["notes_updated_turn"]
        self.identity.update(data.get("identity", {}))
        if self._stub_position is not None and data.get("stub_position") is not None:
            self._stub_position["next"] = data["stub_position"]
        if self.navmap is not None or self.nav_options.map or self.nav_options.move_to:
            self.navmap = NavMap.from_json(data["navmap"])
        self.turns = [
            Turn(
                messages=list(m.ModelMessagesTypeAdapter.validate_python(t["messages"])),
                pending_calls=[
                    m.ToolCallPart(
                        tool_name=c["tool_name"], args=c["args"], tool_call_id=c["tool_call_id"]
                    )
                    for c in t["pending_calls"]
                ],
                action_call_id=t["action_call_id"],
                images_dropped=t["images_dropped"],
                walk=t.get("walk"),
            )
            for t in data["turns"]
        ]
        self._committed = state

    def _serialize(self) -> bytes:
        extra = {} if self.navmap is None else {"navmap": self.navmap.to_json()}
        return json.dumps(
            {
                **extra,
                "version": 2,
                "step": self.step,
                "notes": self.notes,
                "notes_updated_turn": self.notes_updated_turn,
                "identity": {k: v for k, v in self.identity.items() if k == "reported_model"},
                "stub_position": None
                if self._stub_position is None
                else self._stub_position["next"],
                "turns": [
                    {
                        "messages": m.ModelMessagesTypeAdapter.dump_python(
                            turn.messages, mode="json"
                        ),
                        "pending_calls": [
                            {
                                "tool_name": c.tool_name,
                                "args": c.args,
                                "tool_call_id": c.tool_call_id,
                            }
                            for c in turn.pending_calls
                        ],
                        "action_call_id": turn.action_call_id,
                        "images_dropped": turn.images_dropped,
                        **({} if turn.walk is None else {"walk": turn.walk}),
                    }
                    for turn in self.turns
                ],
            }
        ).encode()

    def close(self) -> None:
        pass

    # -- prompts --------------------------------------------------------------------------------

    def _system_prompt(self, ctx: AgentContext) -> str:
        parts = [
            (
                "You are playing a video game. You see the screen as an image each turn and act "
                "by calling exactly one of the action tools. The game is paused while you decide."
            ),
            f"Your goal: {ctx.goal}",
        ]
        if self.briefing_enabled and ctx.briefing:
            parts.append(f"Where you start: {ctx.briefing}")
        if self.explain:
            parts.append(
                "Before each action tool call, write one or two short sentences: what you see "
                "on the screen and what you are trying to do."
            )
        if self.notes_enabled:
            parts.append(self._notes_instructions())
        if self.nav_options.position:
            parts.append(navaid.POSITION_INSTRUCTIONS)
        if self.nav_options.map:
            parts.append(navaid.MAP_INSTRUCTIONS)
        if self.nav_options.move_to:
            parts.append(navaid.MOVE_TO_INSTRUCTIONS)
        catalog: ResourceCatalog = ctx.resources
        for resource in catalog.pinned:
            parts.append(f"## Reference: {resource.title} ({resource.id})\n\n{resource.body}")
        if catalog.catalog:
            lines = [f"- {r.id}: {r.title}. {r.summary}" for r in catalog.catalog]
            parts.append(
                f"## More reference material, available with {READ_RESOURCE}\n\n" + "\n".join(lines)
            )
        return "\n\n".join(parts)

    def _notes_instructions(self) -> str:
        return (
            f"You keep notes in {len(self.sections)} sections, shown to you every turn. Older "
            "turns drop out of your view, so the notes are your only lasting memory. Use "
            f"{UPDATE_NOTES} to replace one or more sections (at most {self.notes_max_chars} "
            "characters each); sections you leave out are kept.\n"
            + "".join(f"- {name}: {spec['guidance']}\n" for name, spec in self.sections.items())
            + "On your first turn, fill in every section you can."
        )

    def _internal_tools(self, catalog: ResourceCatalog) -> list[ToolDefinition]:
        tools = (
            []
            if not self.notes_enabled
            else [
                ToolDefinition(
                    name=UPDATE_NOTES,
                    description=(
                        "Replace one or more sections of your notes; sections you leave out are "
                        "kept. Does not act in the game."
                    ),
                    parameters_json_schema={
                        "type": "object",
                        "properties": {
                            name: {"type": "string", "description": spec["heading"]}
                            for name, spec in self.sections.items()
                        },
                        "additionalProperties": False,
                    },
                )
            ]
        )
        if catalog.catalog:
            tools.append(
                ToolDefinition(
                    name=READ_RESOURCE,
                    description="Read one reference document in full. Does not act in the game.",
                    parameters_json_schema={
                        "type": "object",
                        "properties": {
                            "id": {"type": "string", "enum": [r.id for r in catalog.catalog]}
                        },
                        "required": ["id"],
                        "additionalProperties": False,
                    },
                )
            )
        return tools

    # -- deciding -------------------------------------------------------------------------------

    def act(self, obs: Observation) -> Decision:
        assert self.ctx is not None, "setup() was not called"
        self.step += 1
        turn = Turn(messages=[self._observation_request(obs)])
        if self.navmap is not None and self.turns:
            self.turns[-1].messages = [_without_map(msg) for msg in self.turns[-1].messages]
        self.turns.append(turn)
        self._trim()

        usage = _UsageSum()
        info: dict[str, Any] = {"internal_calls": [], "resources_read": [], "notes_updated": False}
        self._decision_notes = info  # _request adds provider warnings here
        if self._nudged:
            info["notes_nudged"] = True
        if self._shown_navigation:
            info["navigation"] = dict(self._shown_navigation)
        internal_left = self.max_internal_calls
        reasked = False
        thoughts: list[str] = []
        while True:
            response = self._request(usage)
            turn.messages.append(response)
            text = "".join(p.content for p in response.parts if isinstance(p, m.TextPart)).strip()
            reasoning = "".join(
                p.content for p in response.parts if isinstance(p, m.ThinkingPart)
            ).strip()
            if text:
                thoughts.append(text)
            if reasoning:
                info.setdefault("reasoning", "")
                info["reasoning"] += reasoning
            calls = [p for p in response.parts if isinstance(p, m.ToolCallPart)]
            action_calls = [
                c
                for c in calls
                if c.tool_name in self.action_names
                or (c.tool_name == navaid.MOVE_TO and self.nav_options.move_to)
            ]
            if action_calls and action_calls[0].tool_name == navaid.MOVE_TO:
                walk, problem = self._plan_walk(action_calls[0], info)
                if walk is None:
                    # No route: answer without acting, so the model can choose again.
                    if internal_left > 0:
                        internal_left -= 1
                        returns = [
                            m.ToolReturnPart(
                                tool_name=c.tool_name,
                                content=problem
                                if c is action_calls[0]
                                else "Not run: only one action is taken per turn.",
                                tool_call_id=c.tool_call_id,
                            )
                            for c in calls
                        ]
                        turn.messages.append(m.ModelRequest(parts=returns))
                        continue
                    info["malformed"] = problem
                    turn.pending_calls = calls
                    turn.action_call_id = action_calls[0].tool_call_id
                    return self._decision(Action("(no action)", {}), thoughts, usage, info)
                turn.pending_calls = calls
                turn.action_call_id = action_calls[0].tool_call_id
                turn.walk = walk
                ignored = [c.tool_name for c in calls if c is not action_calls[0]]
                if ignored:
                    info["ignored_calls"] = ignored
                action = Action("walk", {"buttons": walk["buttons"]})
                return self._decision(action, thoughts, usage, info)

            if action_calls:
                chosen = action_calls[0]
                # Answer every call in this response: internal ones now, the action and any
                # extra calls on the next turn, so the history stays well formed.
                turn.pending_calls = calls
                turn.action_call_id = chosen.tool_call_id
                ignored = [c.tool_name for c in calls if c is not chosen]
                if ignored:
                    info["ignored_calls"] = ignored
                return self._decision(_action(chosen), thoughts, usage, info)

            offered = {t.name for t in self.tools}
            internal = [
                c
                for c in calls
                if c.tool_name in (READ_RESOURCE, UPDATE_NOTES) and c.tool_name in offered
            ]
            if internal and internal_left > 0:
                internal_left -= 1
                returns = [self._run_internal(c, info) for c in calls]
                turn.messages.append(m.ModelRequest(parts=returns))
                continue

            # No usable action call: re-ask once with the reason, then give up and return
            # what the model produced so the runner's invalid-action accounting applies.
            if calls and not internal:
                problem = f"{calls[0].tool_name!r} is not an available tool"
            elif internal:
                problem = "too many reference and notes calls this turn; choose an action now"
            else:
                problem = "no action tool was called"
            if not reasked:
                reasked = True
                info["reasked"] = problem
                parts: list[m.ModelRequestPart] = [
                    m.ToolReturnPart(
                        tool_name=c.tool_name,
                        content=f"Not run: {problem}.",
                        tool_call_id=c.tool_call_id,
                    )
                    for c in calls
                ]
                parts.append(
                    m.UserPromptPart(
                        content=f"{problem.capitalize()}. Call exactly one action tool: "
                        f"{', '.join(sorted(self.action_names))}."
                    )
                )
                turn.messages.append(m.ModelRequest(parts=parts))
                continue
            info["malformed"] = problem
            turn.pending_calls = calls
            if calls:
                turn.action_call_id = calls[0].tool_call_id
                action = _action(calls[0])
            else:
                action = Action("(no action)", {})
            return self._decision(action, thoughts, usage, info)

    def _decision(
        self, action: Action, thoughts: list[str], usage: _UsageSum, info: dict[str, Any]
    ) -> Decision:
        info["requests"] = usage.requests
        self._committed = self._serialize()
        return Decision(
            action=action,
            thought="\n".join(thoughts) or None,
            usage=usage.total(),
            info=info,
        )

    def _observation_request(self, obs: Observation) -> m.ModelRequest:
        parts: list[m.ModelRequestPart] = []
        previous = self.turns[-1] if self.turns else None
        if previous is not None:
            for call in previous.pending_calls:
                if call.tool_call_id == previous.action_call_id:
                    content = self._action_result(obs, previous.walk)
                else:
                    content = "Not run: only one action is taken per turn."
                parts.append(
                    m.ToolReturnPart(
                        tool_name=call.tool_name, content=content, tool_call_id=call.tool_call_id
                    )
                )
        content: list[m.UserContent] = [f"Turn {self.step}."]
        if obs.last_action_error and not parts:
            content.append(f"Your last action was rejected: {obs.last_action_error}")
        if self.notes_enabled:
            content.append(self._render_notes())
        self._nudged = bool(
            self.notes_enabled
            and self.notes_nudge_turns
            and self.step - self.notes_updated_turn >= self.notes_nudge_turns
        )
        if self._nudged:
            content.append(
                f"You have not updated your notes for {self.step - self.notes_updated_turn} "
                "turns. If your goal or plan has changed, an approach has failed, or you have "
                f"learned something about this area, call {UPDATE_NOTES} now."
            )
        nav = _nav_state(obs)
        self._nav = nav
        self._shown_navigation = {}
        if nav is not None and self.nav_options.position:
            self._shown_navigation["position"] = position_line(nav)
            content.append(f"Your position: {position_line(nav)}")
        if self.navmap is not None:
            self.navmap.update(nav, obs.last_action_report)
            if nav is not None and self.nav_options.map:
                text = self.navmap.render(
                    nav, self.nav_options.map_width, self.nav_options.map_height
                )
                self._shown_navigation["map"] = text
                content.append(text)
        for name, part in obs.parts.items():
            if part.source == "nav":
                continue  # privileged; used by the navigation aids, never shown raw
            if part.kind == "image":
                content.append(f"{name}:")
                content.append(m.BinaryContent(data=part.data, media_type="image/png"))
            elif part.kind == "text":
                content.append(f"{name}:\n{part.data}")
            elif part.kind == "json":
                content.append(f"{name}:\n{json.dumps(part.data, sort_keys=True)}")
        parts.append(m.UserPromptPart(content=content))
        return m.ModelRequest(parts=parts)

    def _action_result(self, obs: Observation, walk: Mapping[str, Any] | None = None) -> str:
        if obs.last_action_error:
            return f"Rejected: {obs.last_action_error}"
        report = obs.last_action_report
        if walk is not None:
            text = navaid.walk_result(walk, _nav_state(obs), report)
            if report is not None and report.show:
                text = f"{report.describe()} {text}"
            return f"{text} The screen below shows the result."
        if report is not None and report.show:
            return f"{report.describe()} The screen below shows the result."
        return "Done. The screen below shows the result."

    def _render_notes(self) -> str:
        when = (
            f"last updated on turn {self.notes_updated_turn}"
            if self.notes_updated_turn
            else "never updated"
        )
        lines = [f"Your notes ({when}):"]
        for name, spec in self.sections.items():
            lines.append(f"[{name}] {spec['heading']}: {self.notes[name] or '(empty)'}")
        return "\n".join(lines)

    def _update_notes(self, args: Mapping[str, Any], info: dict[str, Any]) -> str:
        unknown = sorted(set(args) - set(self.sections))
        given = {k: str(v) for k, v in args.items() if k in self.sections and v is not None}
        if not given:
            return f"Nothing updated: give at least one of {', '.join(self.sections)}." + (
                f" Unknown sections: {', '.join(unknown)}." if unknown else ""
            )
        cut = [k for k, v in given.items() if len(v) > self.notes_max_chars]
        for name, text in given.items():
            self.notes[name] = text[: self.notes_max_chars]
        self.notes_updated_turn = self.step
        info["notes_updated"] = True
        info["notes_sections"] = sorted(set(info.get("notes_sections", [])) | set(given))
        info["notes"] = dict(self.notes)
        message = f"Updated: {', '.join(sorted(given))}."
        if cut:
            message += f" Cut to {self.notes_max_chars} characters: {', '.join(cut)}."
        if unknown:
            message += f" Ignored unknown sections: {', '.join(unknown)}."
        return message

    def _run_internal(self, call: m.ToolCallPart, info: dict[str, Any]) -> m.ToolReturnPart:
        args = _args(call)
        record = {"tool": call.tool_name, "args": args}
        assert self.ctx is not None
        if call.tool_name == READ_RESOURCE:
            resource = self.ctx.resources.get(str(args.get("id", "")))
            if resource is None or resource not in self.ctx.resources.catalog:
                content = f"No such resource: {args.get('id')!r}."
                record["error"] = content
            else:
                content = resource.body
                info["resources_read"].append(resource.id)
        elif call.tool_name == UPDATE_NOTES and self.notes_enabled:
            content = self._update_notes(args, info)
        else:
            content = "Not run: only one action is taken per turn, and it must come alone."
        info["internal_calls"].append(record)
        return m.ToolReturnPart(
            tool_name=call.tool_name, content=content, tool_call_id=call.tool_call_id
        )

    def _plan_walk(
        self, call: m.ToolCallPart, info: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        """Route a move_to on the learned map. Returns the walk, or None and why not."""
        args = _args(call)
        record: dict[str, Any] = {"tool": navaid.MOVE_TO, "args": args}
        info["move_to"] = record
        x, y = args.get("x"), args.get("y")
        nav = self._nav
        if set(args) != {"x", "y"} or not all(
            isinstance(v, int) and not isinstance(v, bool) for v in (x, y)
        ):
            problem = "Not run: move_to takes two integers, x and y."
        elif nav is None or self.navmap is None or not nav.free:
            problem = (
                "Not run: you cannot walk right now (text, a menu, a battle or a scripted "
                "scene). Use press_buttons."
            )
        elif (x, y) == (nav.x, nav.y):
            problem = f"Not run: you are already at x={x}, y={y}."
        else:
            path = self.navmap.route(nav.area, (nav.x, nav.y), (x, y), self.nav_options.costs)
            if path is None:
                problem = (
                    f"Not run: no route to x={x}, y={y} is known in this area. Choose another "
                    "destination, or use press_buttons."
                )
            else:
                buttons = navaid.buttons_for(path, nav.moves)
                cut = len(buttons) > self.max_walk
                walk = {
                    "area": nav.area,
                    "from": [nav.x, nav.y],
                    "target": [x, y],
                    "buttons": buttons[: self.max_walk],
                    "route_length": len(buttons),
                    "cut": cut,
                }
                record["walk"] = dict(walk)
                return walk, ""
        record["error"] = problem
        return None, problem

    # -- context management ---------------------------------------------------------------------

    def _trim(self) -> None:
        """Bound the context in blocks, so the prompt prefix stays byte-stable between cuts and
        provider prompt caching applies.

        History grows to 2 x history_turns turns, then is cut back to history_turns.
        Screenshots likewise: up to 2 x image_turns turns carry one, then all but the last
        image_turns are replaced by a text stub. Replacing one old screenshot per turn instead
        would change a message in the middle of the history on every request.
        """
        with_images = [t for t in self.turns if not t.images_dropped]
        if len(with_images) > 2 * self.image_turns:
            for turn in with_images[: -self.image_turns]:
                turn.images_dropped = True
                turn.messages = [
                    _without_images(msg) if isinstance(msg, m.ModelRequest) else msg
                    for msg in turn.messages
                ]
        if len(self.turns) <= 2 * self.history_turns:
            return
        self.turns = self.turns[-self.history_turns :]
        first = self.turns[0].messages[0]
        assert isinstance(first, m.ModelRequest)
        # The first kept request may answer a call from a dropped response: turn the answers
        # into plain text so the history stays well formed.
        kept: list[m.ModelRequestPart] = []
        for part in first.parts:
            if isinstance(part, m.ToolReturnPart):
                kept.append(
                    m.UserPromptPart(content=f"(Result of your previous action: {part.content})")
                )
            else:
                kept.append(part)
        self.turns[0].messages[0] = m.ModelRequest(parts=kept)

    def _messages(self) -> list[m.ModelMessage]:
        history = [message for turn in self.turns for message in turn.messages]
        first = history[0]
        assert isinstance(first, m.ModelRequest)
        history[0] = m.ModelRequest(
            parts=[m.SystemPromptPart(content=self.system_prompt), *first.parts]
        )
        return history

    # -- model calls ----------------------------------------------------------------------------

    def _settings(self) -> dict[str, Any]:
        settings: dict[str, Any] = {"max_tokens": self.max_tokens}
        if self.model_name.startswith("anthropic:"):
            settings |= {
                "anthropic_cache_tool_definitions": True,
                "anthropic_cache_instructions": True,
                "anthropic_cache": True,
            }
        return settings

    def _request(self, usage: _UsageSum) -> m.ModelResponse:
        assert self._model is not None
        messages = self._messages()
        parameters = models.ModelRequestParameters(
            function_tools=self.tools, allow_text_output=True
        )
        for attempt in range(self.api_retries + 1):
            started = time.monotonic()
            try:
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    response = model_request_sync(
                        self._model,
                        messages,
                        model_settings=self._settings(),  # type: ignore[arg-type]
                        model_request_parameters=parameters,
                    )
                self._sort_warnings(caught)
            except TRANSIENT as exc:
                self._log_exchange(messages, None, error=f"{type(exc).__name__}: {exc}")
                if attempt == self.api_retries:
                    raise AgentError(
                        f"model request failed after {attempt + 1} attempts: {exc}"
                    ) from exc
                self.sleep(self.retry_backoff_s * 2**attempt)
                continue
            except pai_errors.ModelAPIError as exc:
                self._log_exchange(messages, None, error=f"{type(exc).__name__}: {exc}")
                raise AgentError(f"model request failed: {exc}") from exc
            usage.add(response, self._price(response), time.monotonic() - started)
            if response.model_name and self.identity.get("model") != "stub":
                self.identity["reported_model"] = response.model_name
            self._log_exchange(messages, response)
            return response
        raise AssertionError("unreachable")

    def _sort_warnings(self, caught: list[warnings.WarningMessage]) -> None:
        """Record dropped thinking blocks in the trace instead of on stderr; pass any other
        warning on unchanged.

        A provider that binds thinking blocks to the prefix that produced them drops the
        ones replayed after a history cut (design §15); the request still succeeds.
        """
        for w in caught:
            if "StaleThinkingBlock" in type(w.message).__name__:
                self._decision_notes["thinking_dropped"] = (
                    self._decision_notes.get("thinking_dropped", 0) + 1
                )
                self._decision_notes.setdefault("warnings", []).append(str(w.message))
            else:
                warnings.warn_explicit(w.message, w.category, w.filename, w.lineno)

    def _log_exchange(
        self, messages: Sequence[m.ModelMessage], response: m.ModelResponse | None, error: str = ""
    ) -> None:
        if self.exchanges_path is None:
            return
        entry = {
            "step": self.step,
            "model": self.model_name,
            "settings": self._settings(),
            "tools": [t.name for t in self.tools],
            "request": _redact_images(
                m.ModelMessagesTypeAdapter.dump_python(list(messages), mode="json")
            ),
            "response": None
            if response is None
            else m.ModelMessagesTypeAdapter.dump_python([response], mode="json")[0],
            "error": error or None,
        }
        with self.exchanges_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, default=str) + "\n")


# -- helpers ------------------------------------------------------------------------------------


class _UsageSum:
    def __init__(self) -> None:
        self.requests = 0
        self.input_tokens: int | None = 0
        self.output_tokens: int | None = 0
        self.cache_read: int | None = 0
        self.cache_write: int | None = 0
        self.cost: Decimal | None = Decimal(0)
        self.latency = 0.0

    def add(self, response: m.ModelResponse, cost: Decimal | None, latency: float) -> None:
        u = response.usage
        self.requests += 1
        self.input_tokens = _plus(self.input_tokens, u.input_tokens)
        self.output_tokens = _plus(self.output_tokens, u.output_tokens)
        self.cache_read = _plus(self.cache_read, u.cache_read_tokens)
        self.cache_write = _plus(self.cache_write, u.cache_write_tokens)
        self.cost = None if cost is None or self.cost is None else self.cost + cost
        self.latency += latency

    def total(self) -> Usage:
        return Usage(
            requests=self.requests,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            cache_read_tokens=self.cache_read,
            cache_write_tokens=self.cache_write,
            cost_usd=self.cost,
            latency_s=round(self.latency, 3),
        )


def _sections(value: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """Validate `notes_sections`: name -> {heading, guidance}, in the order given."""
    if not isinstance(value, Mapping) or not value:
        raise ValueError("notes_sections must name at least one section")
    sections = {}
    for name, spec in value.items():
        if not str(name).isidentifier():
            raise ValueError(f"notes_sections: {name!r} is not a valid section name")
        if not isinstance(spec, Mapping) or set(spec) != {"heading", "guidance"}:
            raise ValueError(f"notes_sections.{name} needs exactly 'heading' and 'guidance'")
        sections[str(name)] = {"heading": str(spec["heading"]), "guidance": str(spec["guidance"])}
    return sections


def _plus(total: int | None, value: int | None) -> int | None:
    return None if total is None or value is None else total + value


def _response_price(response: m.ModelResponse) -> Decimal | None:
    """The provider price of one response, or None when the model has no known price."""
    try:
        return Decimal(str(response.cost().total_price))
    except (LookupError, ValueError, AttributeError):
        return None


def _nav_state(obs: Observation) -> NavState | None:
    for part in obs.parts.values():
        if part.source == "nav" and part.data is not None:
            return NavState.from_json(part.data)
    return None


def _tool(spec: ActionSpec) -> ToolDefinition:
    return ToolDefinition(
        name=spec.name, description=spec.description, parameters_json_schema=spec.parameters
    )


def _args(call: m.ToolCallPart) -> dict[str, Any]:
    try:
        return dict(call.args_as_dict())
    except (ValueError, TypeError):
        return {"_unparsed": str(call.args)}


def _action(call: m.ToolCallPart) -> Action:
    return Action(call.tool_name, _args(call))


def _without_images(request: m.ModelRequest) -> m.ModelRequest:
    parts: list[m.ModelRequestPart] = []
    for part in request.parts:
        if isinstance(part, m.UserPromptPart) and not isinstance(part.content, str):
            content = [
                IMAGE_STUB if isinstance(c, m.BinaryContent) and c.is_image else c
                for c in part.content
            ]
            parts.append(m.UserPromptPart(content=content, timestamp=part.timestamp))
        else:
            parts.append(part)
    return m.ModelRequest(parts=parts)


def _without_map(message: m.ModelMessage) -> m.ModelMessage:
    if not isinstance(message, m.ModelRequest):
        return message
    parts: list[m.ModelRequestPart] = []
    for part in message.parts:
        if isinstance(part, m.UserPromptPart) and not isinstance(part.content, str):
            parts.append(
                m.UserPromptPart(content=replace_maps(part.content), timestamp=part.timestamp)
            )
        else:
            parts.append(part)
    return m.ModelRequest(parts=parts)


def _redact_images(value: Any) -> Any:
    """Replace inline image bytes with their hash, so exchanges.jsonl stays readable."""
    if isinstance(value, dict):
        if value.get("kind") == "binary" and str(value.get("media_type", "")).startswith("image/"):
            data = str(value.get("data", ""))
            return {
                "kind": "binary",
                "media_type": value.get("media_type"),
                "image": f"(image omitted from the log; {len(data)} encoded characters, "
                f"sha256 of encoding {hashlib.sha256(data.encode()).hexdigest()[:16]})",
            }
        return {k: _redact_images(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_images(v) for v in value]
    return value
