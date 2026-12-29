"""Run artifacts: the run directory, the manifest and the event sinks."""

from __future__ import annotations

import hashlib
import json
import secrets
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

from PIL.Image import Image

from dunsparce.core.navigation import summary_text
from dunsparce.core.types import Part

SCHEMA_VERSION = 1


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_run_id(scenario: str, agent: str) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    name = scenario.split("/")[-1]
    return f"{stamp}-{name}-{agent}-{secrets.token_hex(2)}"


def to_jsonable(value: Any) -> Any:
    """Best-effort conversion for events and manifests."""
    if isinstance(value, Mapping):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [to_jsonable(v) for v in value]
    if isinstance(value, str | int | float | bool) or value is None:
        return value
    if isinstance(value, bytes):
        return {"bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()}
    if isinstance(value, Path):
        return str(value)
    return str(value)


class RunDirectory:
    """Everything a run writes, in one place.

    runs/<id>/run.json, events.jsonl, frames/, observations/, start.state, checkpoints/, agent/
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.frames_dir = path / "frames"
        self.obs_dir = path / "observations"
        self.checkpoints_dir = path / "checkpoints"
        self.agent_dir = path / "agent"
        for d in (self.frames_dir, self.obs_dir, self.checkpoints_dir, self.agent_dir):
            d.mkdir(parents=True, exist_ok=True)

    @classmethod
    def create(cls, root: Path, run_id: str) -> RunDirectory:
        path = root / run_id
        path.mkdir(parents=True, exist_ok=False)
        return cls(path)

    def write_manifest(self, manifest: Mapping[str, Any]) -> None:
        tmp = self.path / "run.json.tmp"
        tmp.write_text(json.dumps(to_jsonable(manifest), indent=2) + "\n")
        tmp.replace(self.path / "run.json")

    def write_start_state(self, state: bytes) -> str:
        (self.path / "start.state").write_bytes(state)
        return hashlib.sha256(state).hexdigest()

    def write_frame(self, step: int, image: Image) -> str:
        rel = f"frames/{step:06d}.png"
        image.save(self.path / rel)
        return rel

    def record_parts(self, parts: Mapping[str, Part]) -> dict[str, Any]:
        """Describe what the agent was shown. Images are stored once by content hash."""
        out: dict[str, Any] = {}
        for name, part in parts.items():
            entry: dict[str, Any] = {
                "kind": part.kind,
                "visibility": part.visibility,
                "source": part.source,
            }
            if part.kind == "image":
                digest = hashlib.sha256(part.data).hexdigest()
                rel = f"observations/{digest[:16]}.png"
                target = self.path / rel
                if not target.exists():
                    target.write_bytes(part.data)
                entry["ref"] = rel
            elif part.kind in ("text", "json"):
                entry["data"] = to_jsonable(part.data)
            else:
                shape = getattr(part.data, "shape", None)
                entry["shape"] = list(shape) if shape is not None else None
            out[name] = entry
        return out

    def write_checkpoint(
        self, step: int, state: bytes, agent_state: bytes | None, meta: Mapping[str, Any]
    ) -> str:
        stem = self.checkpoints_dir / f"{step:06d}"
        stem.with_suffix(".state").write_bytes(state)
        if agent_state is not None:
            stem.with_suffix(".agent").write_bytes(agent_state)
        stem.with_suffix(".json").write_text(json.dumps(to_jsonable(meta), indent=2) + "\n")
        return f"checkpoints/{step:06d}"


class JsonlSink:
    """Append-only events.jsonl, flushed per event."""

    def __init__(self, path: Path) -> None:
        self._file = path.open("a", encoding="utf-8")

    def emit(self, event: Mapping[str, Any]) -> None:
        self._file.write(json.dumps(to_jsonable(event), sort_keys=False) + "\n")
        self._file.flush()

    def close(self) -> None:
        self._file.close()


class ConsoleSink:
    """One line per step, then the outcome."""

    def __init__(self, stream: IO[str] | None = None) -> None:
        self.stream = stream or sys.stdout

    def emit(self, event: Mapping[str, Any]) -> None:
        kind = event.get("type")
        if kind == "run_started":
            line = f"run {event['run_id']}: {event['scenario']} with {event['agent']}"
        elif kind == "step":
            line = f"step {event['step']:>4} {_format_action(event['action'])}"
            if event.get("action_error"):
                line += f"  REJECTED: {event['action_error']}"
            if event.get("thought"):
                line += f"  | {event['thought']}"
        elif kind == "milestone":
            line = f"  milestone {event['name']} at step {event['step']}"
        elif kind == "error":
            line = f"  error: {event['message']}"
        elif kind == "run_ended":
            reason = event["stop_reason"] or "crashed"
            line = f"stopped: {reason} after {event['totals']['steps']} steps"
            if event["totals"].get("navigation"):
                line += f"\nnavigation: {summary_text(event['totals']['navigation'])}"
            if event.get("run_dir"):
                line += f"\nrun directory: {event['run_dir']}"
        else:
            return
        print(line, file=self.stream, flush=True)

    def close(self) -> None:
        pass


def _format_action(action: Mapping[str, Any]) -> str:
    args = ", ".join(f"{k}={v!r}" for k, v in action.get("args", {}).items())
    return f"{action.get('name')}({args})"
