"""Markdown resources: knowledge, skills and strategy that components contribute and an
experiment selects.

A resource is a Markdown file that starts with front matter:

    ---
    id: gen1/type-chart
    title: Generation I type matchups
    summary: Which attack types are strong or weak against which.
    kind: knowledge          # knowledge | skill | strategy | walkthrough
    scope: generation:1      # generic | generation:N | game:<id> | component:<id>
    version: 1
    ---

No retrieval system: a directory walk and a dict.
"""

from __future__ import annotations

import fnmatch
import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

KINDS = frozenset({"knowledge", "skill", "strategy", "walkthrough"})
REQUIRED = ("id", "title", "summary", "kind", "scope", "version")


class ResourceError(ValueError):
    pass


@dataclass(frozen=True)
class Resource:
    id: str
    title: str
    summary: str
    kind: str
    scope: str
    version: str
    body: str
    sha256: str
    path: Path

    def record(self, selection: str) -> dict[str, str]:
        return {
            "id": self.id,
            "version": self.version,
            "sha256": self.sha256,
            "kind": self.kind,
            "scope": self.scope,
            "selection": selection,
        }


@dataclass(frozen=True)
class ResourceCatalog:
    """What the agent is given: pinned resources in full, catalog resources by summary."""

    pinned: Sequence[Resource] = ()
    catalog: Sequence[Resource] = ()
    _index: dict[str, Resource] = field(default_factory=dict, compare=False, repr=False)

    def __post_init__(self) -> None:
        for r in (*self.pinned, *self.catalog):
            self._index[r.id] = r

    def get(self, resource_id: str) -> Resource | None:
        return self._index.get(resource_id)

    def records(self) -> list[dict[str, str]]:
        return [r.record("pinned") for r in self.pinned] + [
            r.record("catalog") for r in self.catalog
        ]


def parse_resource(path: Path) -> Resource:
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ResourceError(f"{path}: must start with '---' front matter")
    try:
        end = next(i for i, line in enumerate(lines[1:], start=1) if line.strip() == "---")
    except StopIteration:
        raise ResourceError(f"{path}: front matter is not closed with '---'") from None
    meta: dict[str, str] = {}
    for line in lines[1:end]:
        content = line.split("#", 1)[0].strip()
        if not content:
            continue
        key, sep, value = content.partition(":")
        if not sep:
            raise ResourceError(f"{path}: front matter line is not 'key: value': {line!r}")
        meta[key.strip()] = value.strip()
    missing = [k for k in REQUIRED if not meta.get(k)]
    if missing:
        raise ResourceError(f"{path}: front matter is missing {', '.join(missing)}")
    if meta["kind"] not in KINDS:
        raise ResourceError(f"{path}: kind must be one of {sorted(KINDS)}, not {meta['kind']!r}")
    return Resource(
        id=meta["id"],
        title=meta["title"],
        summary=meta["summary"],
        kind=meta["kind"],
        scope=meta["scope"],
        version=meta["version"],
        body="\n".join(lines[end + 1 :]).strip() + "\n",
        sha256=hashlib.sha256(raw).hexdigest(),
        path=path,
    )


def discover(directories: Iterable[Path]) -> dict[str, Resource]:
    found: dict[str, Resource] = {}
    for directory in directories:
        for path in sorted(directory.rglob("*.md")):
            resource = parse_resource(path)
            if resource.id in found:
                raise ResourceError(
                    f"resource id {resource.id!r} is defined twice: "
                    f"{found[resource.id].path} and {path}"
                )
            found[resource.id] = resource
    return found


def select(
    available: dict[str, Resource], pinned: Sequence[str], catalog: Sequence[str]
) -> tuple[ResourceCatalog, list[str]]:
    """Resolve the experiment's selection. Returns the catalog and a list of problems."""
    problems = []
    chosen_pinned = []
    for rid in pinned:
        if rid in available:
            chosen_pinned.append(available[rid])
        else:
            problems.append(
                f"resources.pinned: unknown resource {rid!r} "
                f"(available: {', '.join(sorted(available)) or 'none'})"
            )
    pinned_ids = {r.id for r in chosen_pinned}
    chosen_catalog: dict[str, Resource] = {}
    for pattern in catalog:
        matches = [rid for rid in sorted(available) if fnmatch.fnmatchcase(rid, pattern)]
        if not matches:
            problems.append(f"resources.catalog: {pattern!r} matches no resource")
        for rid in matches:
            if rid not in pinned_ids:
                chosen_catalog[rid] = available[rid]
    return ResourceCatalog(tuple(chosen_pinned), tuple(chosen_catalog.values())), problems
