"""Reading run directories, listing them, and comparing two runs."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class RunNotFound(Exception):
    pass


@dataclass(frozen=True)
class RunRecord:
    path: Path
    manifest: dict[str, Any]
    events: list[dict[str, Any]]

    @property
    def steps(self) -> list[dict[str, Any]]:
        return [e for e in self.events if e.get("type") == "step"]

    @property
    def run_id(self) -> str:
        return self.manifest.get("run_id") or self.path.name


def load_run(path: Path) -> RunRecord:
    """Read a run directory. Tolerates a run that is still going or crashed: a missing
    outcome, and a partly written last line of events.jsonl."""
    if not (path / "run.json").is_file():
        raise RunNotFound(f"not a run directory (no run.json): {path}")
    manifest = json.loads((path / "run.json").read_text())
    events = []
    events_path = path / "events.jsonl"
    if events_path.is_file():
        for line in events_path.read_text().splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue  # a line being written when the run stopped
    return RunRecord(path, manifest, events)


def iter_runs(root: Path) -> Iterator[RunRecord]:
    if not root.is_dir():
        return
    records = []
    for child in root.iterdir():
        if (child / "run.json").is_file():
            try:
                records.append(load_run(child))
            except (json.JSONDecodeError, OSError):
                continue
    yield from sorted(records, key=lambda r: (r.manifest.get("started_at") or "", r.path.name))


def summary_line(record: RunRecord) -> str:
    m = record.manifest
    agent = m.get("agent", {})
    who = agent.get("type", "?")
    if agent.get("model"):
        who += f":{agent['model']}"
    totals = m.get("totals") or {}
    milestones = m.get("milestones") or []
    fields = [
        record.path.name,
        m.get("label") or "-",
        m.get("scenario", "?"),
        who,
        m.get("stop_reason") or ("running" if not m.get("ended_at") else "crashed"),
        milestones[-1]["name"] if milestones else "-",
        f"{totals.get('steps', len(record.steps))} steps",
        f"${totals['cost_usd']}"
        if totals.get("cost_usd") not in (None, "unknown")
        else "cost unknown",
    ]
    return "  ".join(str(f) for f in fields)


def flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for key, child in value.items():
            out.update(flatten(child, f"{prefix}.{key}" if prefix else str(key)))
        return out
    return {prefix: value}


def diff_runs(a: RunRecord, b: RunRecord) -> list[tuple[str, Any, Any]]:
    """Configuration keys, label and assistance entries that differ between two runs."""

    def comparable(record: RunRecord) -> dict[str, Any]:
        m = record.manifest
        flat = {"label": m.get("label")}  # group and trial are bookkeeping, not configuration
        flat.update(flatten(m.get("config", {}), "config"))
        flat.update(flatten(m.get("assistance", {}), "assistance"))
        return flat

    left, right = comparable(a), comparable(b)
    missing = object()
    rows = []
    for key in sorted(set(left) | set(right)):
        x, y = left.get(key, missing), right.get(key, missing)
        if x != y:
            rows.append((key, None if x is missing else x, None if y is missing else y))
    return rows
