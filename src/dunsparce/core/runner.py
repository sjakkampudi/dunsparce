"""The observe-act loop. The runner asks, the agent decides, the environment advances."""

from __future__ import annotations

import signal
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dunsparce.core.environment import Environment
from dunsparce.core.evaluation import MilestoneEvaluator
from dunsparce.core.limits import LimitTracker
from dunsparce.core.navigation import ActionReport, NavStats, nav_reader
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

RESUMABLE_LIMITS = frozenset(
    {
        StopReason.STEP_LIMIT,
        StopReason.FRAME_LIMIT,
        StopReason.TIME_LIMIT,
        StopReason.SPEND_LIMIT,
        StopReason.COST_UNKNOWN,
        StopReason.INVALID_ACTIONS,
    }
)


@dataclass(frozen=True)
class ResumePoint:
    """Where a resumed run continues: a checkpoint's emulator state, agent state and
    counters."""

    state: bytes
    agent_state: bytes | None
    meta: dict[str, Any]


@contextmanager
def held_interrupt(pending: list[int]) -> Iterator[None]:
    """Hold Ctrl-C while the block runs and note it in `pending`, so a step is never cut off
    half executed (a button still held, the step unrecorded). The caller acts on it after
    the step is recorded."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    previous = signal.signal(signal.SIGINT, lambda signum, frame: pending.append(signum))
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)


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
        resume: ResumePoint | None = None,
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
        self.resume = resume
        self.evaluator = MilestoneEvaluator(scenario, env.game, env.emulator)
        self.tracker: LimitTracker | None = None
        self.longest_unchanged = 0
        self.unchanged_streak = 0
        self.last_checkpoint_step: int | None = None
        self.last_action_error: str | None = None
        self.last_action_report: ActionReport | None = None
        self.step_hashes: list[str] = []
        # Press outcomes are summarised only for games that offer the navigation contract.
        self.nav_stats: NavStats | None = NavStats() if nav_reader(env.game) else None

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
            "counters": self.tracker.counters(),
            "longest_unchanged_screen_streak": self.longest_unchanged,
            "unchanged_streak": self.unchanged_streak,
            "last_action_error": self.last_action_error,
            "milestones": [vars(h) for h in self.evaluator.reached],
            "agent_state": agent_state is not None,
        }
        if self.nav_stats is not None:
            meta["navigation"] = self.nav_stats.to_json()
        if self.last_action_report is not None:
            meta["last_action_report"] = self.last_action_report.to_json()
        ref = self.run_dir.write_checkpoint(step, state, agent_state, meta)
        self.last_checkpoint_step = step
        self.emit({"type": "checkpoint", "step": step, "ref": ref, "reason": reason})

    # -- the loop -----------------------------------------------------------------------------

    def run(self) -> RunResult:
        self.tracker = tracker = LimitTracker(self.limits, self.clock)
        self.manifest["started_at"] = utc_now()
        reason: StopReason | None = None
        error: str | None = None
        try:
            start = self.resume.state if self.resume is not None else self.start_state
            try:
                obs = self.env.reset(self.rom, start)
            except EmulatorError as exc:
                error = str(exc)
                reason = StopReason.EMULATOR_ERROR
                obs = None
            if obs is not None:
                reason, error = self._loop(obs, tracker)
                if reason in RESUMABLE_LIMITS and self.last_checkpoint_step != self.env.step_count:
                    self.checkpoint(reason.value)  # so `dunsparce resume` can raise the limit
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
        resume = self.resume
        if resume is None:
            if self.run_dir is not None:
                self.manifest["start_state_sha256"] = self.run_dir.write_start_state(env.snapshot())
                self.run_dir.write_frame(0, env.screen())
        else:
            meta = resume.meta
            env.step_count, env.frame = meta["step"], meta["frame"]
            tracker.restore(meta["counters"])
            self.evaluator.reached = [MilestoneHit(**hit) for hit in meta["milestones"]]
            self.longest_unchanged = meta.get("longest_unchanged_screen_streak", 0)
            if self.nav_stats is not None and "navigation" in meta:
                self.nav_stats = NavStats.from_json(meta["navigation"])
            report = meta.get("last_action_report")
            obs = env.observe(
                meta.get("last_action_error"),
                None if report is None else ActionReport.from_json(report),
            )
        self.write_manifest()

        workdir = (
            self.run_dir.agent_dir
            if self.run_dir is not None
            else Path(tempfile.mkdtemp(prefix="dunsparce-agent-"))
        )
        ctx = AgentContext(
            goal=self.scenario.goal,
            briefing=self.scenario.briefing,
            actions=env.actions.specs(),
            observation_parts=env.part_specs(),
            seed=self.seed,
            workdir=workdir,
            resources=self.resources or ResourceCatalog(),
        )
        common = {
            "run_id": self.manifest.get("run_id"),
            "scenario": self.scenario.id,
            "agent": dict(self.agent.identity).get("type", "agent"),
            "seed": self.seed,
        }
        if resume is None:
            self.emit({"type": "run_started", **common, "start_state_hash": env.state_hash()})
        else:
            self.emit(
                {
                    "type": "run_resumed",
                    **common,
                    "step": env.step_count,
                    "state_hash": env.state_hash(),
                    "agent_state": resume.agent_state is not None,
                }
            )
        try:
            self.agent.setup(ctx)
            if resume is not None and resume.agent_state is not None:
                self.agent.load(resume.agent_state)
        except AgentError as exc:
            self.emit({"type": "error", "message": f"agent setup failed: {exc}", "step": 0})
            return StopReason.AGENT_ERROR, str(exc)

        if resume is None:
            progress = self.evaluator.check(0, 0)
            self._emit_milestones(progress.new)
            if progress.success:
                return StopReason.SUCCESS, None

        last_screen = env.screen_hash()
        streak = resume.meta.get("unchanged_streak", 0) if resume is not None else 0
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
            interrupted: list[int] = []
            with held_interrupt(interrupted):
                try:
                    result = env.step(decision.action)
                except EmulatorError as exc:
                    message = f"emulator: {exc}"
                    self.emit({"type": "error", "message": message, "step": env.step_count})
                    return StopReason.EMULATOR_ERROR, str(exc)
                tracker.add_step(result.frames, invalid=result.error is not None)
                progress = self.evaluator.check(env.step_count, env.frame)

                screen_hash = env.screen_hash()
                streak = streak + 1 if screen_hash == last_screen else 0
                last_screen = screen_hash
                self.longest_unchanged = max(self.longest_unchanged, streak)
                self.unchanged_streak = streak
                self.last_action_error = result.error
                self.last_action_report = result.report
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
                if result.report is not None:
                    event["presses"] = [p.to_json() for p in result.report.presses]
                    if result.report.stopped is not None:
                        event["stopped_early"] = result.report.stopped
                    if self.nav_stats is not None:
                        self.nav_stats.add_action(result.report.presses)
                if self.run_dir is not None:
                    event["observation"] = self.run_dir.record_parts(obs.parts)
                    event["frame_ref"] = self.run_dir.write_frame(env.step_count, env.screen())
                self.emit(event)
                self._emit_milestones(progress.new)

                if self.checkpoint_every and env.step_count % self.checkpoint_every == 0:
                    self.checkpoint("periodic")
            if progress.success:
                return StopReason.SUCCESS, None
            if interrupted:
                raise KeyboardInterrupt
            obs = result.observation

    def _emit_milestones(self, hits: Sequence[MilestoneHit]) -> None:
        for hit in hits:
            self.emit({"type": "milestone", "name": hit.name, "step": hit.step, "frame": hit.frame})

    def _finish(self, reason: StopReason | None, error: str | None) -> RunResult:
        tracker = self.tracker
        assert tracker is not None
        totals = tracker.totals() | {"longest_unchanged_screen_streak": self.longest_unchanged}
        if self.nav_stats is not None:
            totals["navigation"] = self.nav_stats.totals()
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
