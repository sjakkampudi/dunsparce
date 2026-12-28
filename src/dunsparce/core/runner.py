"""The observe-act loop. The runner asks, the agent decides, the environment advances."""

from __future__ import annotations

import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dunsparce.core.environment import Environment
from dunsparce.core.evaluation import MilestoneEvaluator
from dunsparce.core.limits import LimitTracker
from dunsparce.core.protocols import Agent, EventSink
from dunsparce.core.resources import ResourceCatalog
from dunsparce.core.trace import RunDirectory, utc_now
from dunsparce.core.types import (
    AgentContext,
    AgentError,
    EmulatorError,
    Limits,
    MilestoneHit,
    Observation,
    Scenario,
    StopReason,
)


@dataclass
class RunResult:
    stop_reason: StopReason
    totals: dict[str, Any]
    milestones: list[MilestoneHit]
    run_dir: Path | None
    final_state_hash: str | None
    step_hashes: list[str] = field(default_factory=list)


class Runner:
    def __init__(
        self,
        env: Environment,
        agent: Agent,
        scenario: Scenario,
        limits: Limits,
        *,
        rom: bytes,
        start_state: bytes | None,
        seed: int,
        run_dir: RunDirectory | None = None,
        sinks: Sequence[EventSink] = (),
        manifest: dict[str, Any] | None = None,
        checkpoint_every: int | None = None,
        clock: Callable[[], float] = time.monotonic,
        resources: ResourceCatalog | None = None,
    ) -> None:
        self.env = env
        self.agent = agent
        self.scenario = scenario
        self.limits = limits
        self.rom = rom
        self.start_state = start_state
        self.seed = seed
        self.run_dir = run_dir
        self.sinks = list(sinks)
        self.manifest = manifest if manifest is not None else {}
        self.checkpoint_every = checkpoint_every
        self.clock = clock
        self.resources = resources
        self.evaluator = MilestoneEvaluator(scenario, env.game, env.emulator)
        self.tracker: LimitTracker | None = None
        self.longest_unchanged = 0
        self.step_hashes: list[str] = []

    # -- events -----------------------------------------------------------------------------

    def emit(self, event: Mapping[str, Any]) -> None:
        stamped = {"type": event["type"], "time": utc_now(), **event}
        for sink in self.sinks:
            sink.emit(stamped)

    def write_manifest(self) -> None:
        if self.run_dir is not None:
            self.run_dir.write_manifest(self.manifest)

    def checkpoint(self, reason: str) -> None:
        if self.run_dir is None or self.tracker is None:
            return
        step = self.env.step_count
        try:
            state = self.env.snapshot()
            agent_state = self.agent.save()
        except Exception as exc:  # noqa: BLE001 - a failed checkpoint must not hide the stop
            self.emit({"type": "error", "message": f"checkpoint failed: {exc}", "step": step})
            return
        meta = {
            "step": step,
            "frame": self.env.frame,
            "reason": reason,
            "totals": self.tracker.totals(),
            "milestones": [vars(h) for h in self.evaluator.reached],
            "agent_state": agent_state is not None,
        }
        ref = self.run_dir.write_checkpoint(step, state, agent_state, meta)
        self.emit({"type": "checkpoint", "step": step, "ref": ref, "reason": reason})

    # -- the loop -----------------------------------------------------------------------------

    def run(self) -> RunResult:
        self.tracker = tracker = LimitTracker(self.limits, self.clock)
        self.manifest["started_at"] = utc_now()
        reason: StopReason | None = None
        error: str | None = None
        try:
            try:
                obs = self.env.reset(self.rom, self.start_state)
            except EmulatorError as exc:
                error = str(exc)
                reason = StopReason.EMULATOR_ERROR
                obs = None
            if obs is not None:
                reason, error = self._loop(obs, tracker)
        except KeyboardInterrupt:
            reason = StopReason.INTERRUPTED
            self.checkpoint("interrupted")
        except BaseException as exc:
            self.emit({"type": "error", "message": f"{type(exc).__name__}: {exc}", "fatal": True})
            self._finish(None, f"crash: {type(exc).__name__}: {exc}")
            raise
        return self._finish(reason, error)

    def _loop(self, obs: Observation, tracker: LimitTracker) -> tuple[StopReason, str | None]:
        env = self.env
        start = env.snapshot()
        if self.run_dir is not None:
            self.manifest["start_state_sha256"] = self.run_dir.write_start_state(start)
            self.run_dir.write_frame(0, env.screen())
        self.write_manifest()

        workdir = (
            self.run_dir.agent_dir
            if self.run_dir is not None
            else Path(tempfile.mkdtemp(prefix="dunsparce-agent-"))
        )
        ctx = AgentContext(
            goal=self.scenario.goal,
            actions=env.actions.specs(),
            observation_parts=env.part_specs(),
            seed=self.seed,
            workdir=workdir,
            resources=self.resources or ResourceCatalog(),
        )
        self.emit(
            {
                "type": "run_started",
                "run_id": self.manifest.get("run_id"),
                "scenario": self.scenario.id,
                "agent": dict(self.agent.identity).get("type", "agent"),
                "seed": self.seed,
                "start_state_hash": env.state_hash(),
            }
        )
        try:
            self.agent.setup(ctx)
        except AgentError as exc:
            self.emit({"type": "error", "message": f"agent setup failed: {exc}", "step": 0})
            return StopReason.AGENT_ERROR, str(exc)

        progress = self.evaluator.check(0, 0)
        self._emit_milestones(progress.new)
        if progress.success:
            return StopReason.SUCCESS, None

        last_screen = env.screen_hash()
        streak = 0
        while True:
            reason = tracker.exceeded()
            if reason is not None:
                return reason, None
            try:
                decision = self.agent.act(obs)
            except AgentError as exc:
                self.emit({"type": "error", "message": f"agent: {exc}", "step": env.step_count})
                self.checkpoint("agent_error")
                return StopReason.AGENT_ERROR, str(exc)
            tracker.add_usage(decision.usage)
            try:
                result = env.step(decision.action)
            except EmulatorError as exc:
                self.emit({"type": "error", "message": f"emulator: {exc}", "step": env.step_count})
                return StopReason.EMULATOR_ERROR, str(exc)
            tracker.add_step(result.frames, invalid=result.error is not None)
            progress = self.evaluator.check(env.step_count, env.frame)

            screen_hash = env.screen_hash()
            streak = streak + 1 if screen_hash == last_screen else 0
            last_screen = screen_hash
            self.longest_unchanged = max(self.longest_unchanged, streak)
            state_hash = env.state_hash()
            self.step_hashes.append(state_hash)

            event: dict[str, Any] = {
                "type": "step",
                "step": env.step_count,
                "frame": env.frame,
                "frames_advanced": result.frames,
                "action": decision.action.to_json(),
                "action_error": result.error,
                "thought": decision.thought,
                "info": dict(decision.info),
                "usage": None if decision.usage is None else decision.usage.to_json(),
                "totals": tracker.totals(),
                "screen_hash": screen_hash,
                "state_hash": state_hash,
                "game_state": dict(progress.state),
            }
            if self.run_dir is not None:
                event["observation"] = self.run_dir.record_parts(obs.parts)
                event["frame_ref"] = self.run_dir.write_frame(env.step_count, env.screen())
            self.emit(event)
            self._emit_milestones(progress.new)

            if self.checkpoint_every and env.step_count % self.checkpoint_every == 0:
                self.checkpoint("periodic")
            if progress.success:
                return StopReason.SUCCESS, None
            obs = result.observation

    def _emit_milestones(self, hits: Sequence[MilestoneHit]) -> None:
        for hit in hits:
            self.emit({"type": "milestone", "name": hit.name, "step": hit.step, "frame": hit.frame})

    def _finish(self, reason: StopReason | None, error: str | None) -> RunResult:
        tracker = self.tracker
        assert tracker is not None
        totals = tracker.totals() | {"longest_unchanged_screen_streak": self.longest_unchanged}
        milestones = list(self.evaluator.reached)
        try:
            final_hash = self.env.state_hash()
        except Exception:  # noqa: BLE001 - the emulator may be the thing that failed
            final_hash = None
        self.manifest["agent"] = dict(self.agent.identity)
        self.manifest.update(
            {
                "ended_at": utc_now(),
                "stop_reason": None if reason is None else reason.value,
                "error": error,
                "milestones": [vars(h) for h in milestones],
                "totals": totals,
                "final_state_hash": final_hash,
            }
        )
        self.write_manifest()
        self.emit(
            {
                "type": "run_ended",
                "stop_reason": None if reason is None else reason.value,
                "error": error,
                "totals": totals,
                "milestones": [vars(h) for h in milestones],
                "final_state_hash": final_hash,
                "run_dir": None if self.run_dir is None else str(self.run_dir.path),
            }
        )
        for sink in self.sinks:
            sink.close()
        return RunResult(
            stop_reason=reason or StopReason.AGENT_ERROR,
            totals=totals,
            milestones=milestones,
            run_dir=None if self.run_dir is None else self.run_dir.path,
            final_state_hash=final_hash,
            step_hashes=self.step_hashes,
        )
