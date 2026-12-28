"""Start states on disk: `states/<game>/<name>.state` with a sidecar `<name>.json`.

States are derived from the ROM, so they are gitignored and rebuilt by `dunsparce state
build`. The sidecar says what a state was made from; a mismatch is an assembly error.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dunsparce.core.protocols import Emulator
from dunsparce.core.trace import utc_now
from dunsparce.core.types import StateRecipe

STATES_DIR = Path("states")


def state_path(game_id: str, name: str, root: Path = STATES_DIR) -> Path:
    return root / game_id / f"{name}.state"


def sidecar_path(state: Path) -> Path:
    return state.with_suffix(".json")


@dataclass(frozen=True)
class LoadedState:
    data: bytes
    sha256: str
    sidecar: dict[str, Any]


def build_state(
    recipe: StateRecipe,
    emulator: Emulator,
    rom: bytes,
    rom_sha1: str,
    game_id: str,
    root: Path = STATES_DIR,
) -> tuple[Path, str]:
    emulator.load(rom)
    recipe.build(emulator)
    path = state_path(game_id, recipe.name, root)
    digest = write_state(
        path,
        emulator,
        rom_sha1=rom_sha1,
        game_id=game_id,
        made_by=f"dunsparce state build {game_id}/{recipe.name}",
        description=recipe.description,
    )
    return path, digest


def write_state(
    path: Path,
    emulator: Emulator,
    *,
    rom_sha1: str,
    game_id: str,
    made_by: str,
    description: str,
) -> str:
    """Save the emulator's current state with its sidecar and a picture of the screen."""
    data = emulator.save_state()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    sidecar = {
        "game": game_id,
        "name": path.stem,
        "sha256": digest,
        "rom_sha1": rom_sha1,
        "emulator": {"name": emulator.name, "version": emulator.version},
        "made_by": made_by,
        "description": description,
        "created_at": utc_now(),
    }
    sidecar_path(path).write_text(json.dumps(sidecar, indent=2) + "\n")
    emulator.screen().save(path.with_suffix(".png"))
    return digest


def load_state_file(
    path: Path, rom_sha1: str, emulator: Emulator
) -> tuple[LoadedState | None, list[str]]:
    """Read a state and check its sidecar against the running ROM and emulator."""
    problems = []
    if not path.is_file():
        return None, [f"start state not found: {path}"]
    side = sidecar_path(path)
    if not side.is_file():
        return None, [f"start state {path} has no sidecar {side.name}"]
    try:
        sidecar = json.loads(side.read_text())
    except json.JSONDecodeError as exc:
        return None, [f"start state sidecar {side} is not valid JSON: {exc}"]
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if sidecar.get("sha256") != digest:
        problems.append(f"start state {path} does not match the hash in its sidecar")
    if sidecar.get("rom_sha1") != rom_sha1:
        problems.append(
            f"start state {path} was made from ROM {sidecar.get('rom_sha1')}, "
            f"not the configured ROM {rom_sha1}"
        )
    made_with = sidecar.get("emulator", {})
    if (made_with.get("name"), made_with.get("version")) != (emulator.name, emulator.version):
        problems.append(
            f"start state {path} was made with {made_with.get('name')} "
            f"{made_with.get('version')}, not {emulator.name} {emulator.version}"
        )
    return LoadedState(data, digest, sidecar), problems
