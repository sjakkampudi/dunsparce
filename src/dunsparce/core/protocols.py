"""Component contracts. Components satisfy these structurally; nothing inherits from them."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from PIL.Image import Image

from dunsparce.core.types import (
    Action,
    ActionSpec,
    AgentContext,
    Decision,
    Observation,
    Part,
    PartSpec,
    RomInfo,
    Scenario,
    StateRecipe,
)


@runtime_checkable
class MemoryReader(Protocol):
    def read(self, address: int, length: int = 1) -> bytes: ...


@runtime_checkable
class Emulator(Protocol):
    name: str
    version: str
    platform: str
    buttons: tuple[str, ...]
    capabilities: frozenset[str]

    def load(self, rom: bytes) -> None: ...
    def run(self, frames: int, held: Collection[str] = ()) -> None: ...
    def screen(self) -> Image: ...
    def read(self, address: int, length: int = 1) -> bytes: ...
    def save_state(self) -> bytes: ...
    def load_state(self, state: bytes) -> None: ...
    def close(self) -> None: ...


@runtime_checkable
class Game(Protocol):
    id: str
    platform: str
    rom_required: bool  # False only for fakes that need no ROM file
    resources_path: Path | None

    def identify(self, rom: bytes) -> RomInfo: ...  # raises ValueError on an unknown ROM
    def state(self, emu: MemoryReader) -> dict[str, Any]: ...  # privileged
    def scenarios(self) -> Mapping[str, Scenario]: ...
    def state_recipes(self) -> Mapping[str, StateRecipe]: ...  # for `dunsparce state build`


@runtime_checkable
class ObservationAdapter(Protocol):
    id: str
    requires: frozenset[str]  # emulator capabilities, optionally "game:<id>"
    parts: Mapping[str, PartSpec]

    def observe(self, emu: Emulator, game: Game) -> Mapping[str, Part]: ...


@runtime_checkable
class ActionAdapter(Protocol):
    id: str

    def specs(self) -> Sequence[ActionSpec]: ...
    def validate(self, action: Action) -> str | None: ...  # error text, or None
    def execute(self, action: Action, emu: Emulator) -> int: ...  # frames advanced


@runtime_checkable
class Agent(Protocol):
    accepts: frozenset[str]  # part kinds
    reports_cost: bool
    identity: Mapping[str, str]

    def setup(self, ctx: AgentContext) -> None: ...
    def act(self, obs: Observation) -> Decision: ...
    def save(self) -> bytes | None: ...
    def load(self, state: bytes) -> None: ...
    def close(self) -> None: ...


@runtime_checkable
class EventSink(Protocol):
    def emit(self, event: Mapping[str, Any]) -> None: ...
    def close(self) -> None: ...
