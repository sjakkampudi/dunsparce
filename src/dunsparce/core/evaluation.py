"""Independent progress measurement. Reads privileged game state; never feeds the agent."""

from __future__ import annotations

from dunsparce.core.protocols import Emulator, Game
from dunsparce.core.types import MilestoneHit, Progress, Scenario


class MilestoneEvaluator:
    def __init__(self, scenario: Scenario, game: Game, emulator: Emulator) -> None:
        self.scenario = scenario
        self.game = game
        self.emulator = emulator
        self.reached: list[MilestoneHit] = []

    def check(self, step: int, frame: int) -> Progress:
        state = self.game.state(self.emulator)
        done = {hit.name for hit in self.reached}
        new = [
            MilestoneHit(m.name, step, frame)
            for m in self.scenario.milestones
            if m.name not in done and m.predicate(state)
        ]
        self.reached.extend(new)
        success = any(hit.name == self.scenario.success for hit in self.reached)
        return Progress(milestones=list(self.reached), new=new, state=state, success=success)
