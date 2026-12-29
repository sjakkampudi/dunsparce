"""The environment: emulator, game and adapters composed behind reset/step."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence

from PIL.Image import Image

from dunsparce.core.protocols import ActionAdapter, Emulator, Game, ObservationAdapter
from dunsparce.core.types import Action, EmulatorError, Observation, Part, StepResult


class Environment:
    """Owns the emulator. Frames advance only inside `step`, so the game is paused while the
    agent decides."""

    def __init__(
        self,
        emulator: Emulator,
        game: Game,
        observers: Sequence[ObservationAdapter],
        actions: ActionAdapter,
    ) -> None:
        self.emulator = emulator
        self.game = game
        self.observers = list(observers)
        self.actions = actions
        self.step_count = 0
        self.frame = 0

    def reset(self, rom: bytes, start_state: bytes | None) -> Observation:
        try:
            self.emulator.load(rom)
            if start_state is not None:
                self.emulator.load_state(start_state)
        except Exception as exc:
            raise EmulatorError(f"could not start the emulator: {exc}") from exc
        self.step_count = 0
        self.frame = 0
        return self._observe(None)

    def step(self, action: Action) -> StepResult:
        self.step_count += 1
        error = self.actions.validate(action)
        frames = 0
        report = None
        if error is None:
            try:
                frames = self.actions.execute(action, self.emulator)
            except Exception as exc:
                raise EmulatorError(f"{type(exc).__name__}: {exc}") from exc
            self.frame += frames
            report = getattr(self.actions, "last_report", None)
        return StepResult(
            observation=self._observe(error, report), frames=frames, error=error, report=report
        )

    def observe(self, error: str | None = None, report: object = None) -> Observation:
        """The current observation, without advancing (used when resuming)."""
        return self._observe(error, report)

    def _observe(self, error: str | None, report: object = None) -> Observation:
        parts: dict[str, Part] = {}
        for observer in self.observers:
            parts.update(observer.observe(self.emulator, self.game))
        return Observation(
            step=self.step_count,
            frame=self.frame,
            parts=parts,
            last_action_error=error,
            last_action_report=report,
        )

    def screen(self) -> Image:
        return self.emulator.screen()

    def snapshot(self) -> bytes:
        return self.emulator.save_state()

    def restore(self, state: bytes) -> None:
        self.emulator.load_state(state)

    def state_hash(self) -> str:
        return hashlib.sha256(self.snapshot()).hexdigest()

    def screen_hash(self) -> str:
        image = self.screen()
        return hashlib.sha256(image.mode.encode() + image.tobytes()).hexdigest()

    def part_specs(self) -> Mapping[str, object]:
        specs: dict[str, object] = {}
        for observer in self.observers:
            specs.update(observer.parts)
        return specs
