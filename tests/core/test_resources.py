from __future__ import annotations

from pathlib import Path

import pytest

from dunsparce.core.resources import ResourceError, discover, parse_resource, select

GOOD = """---
id: {id}
title: A title
summary: A summary.
kind: knowledge   # a comment
scope: generic
version: 2
---
# Body

Text.
"""


def write(directory: Path, name: str, text: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(text)
    return path


def test_parse(tmp_path: Path) -> None:
    r = parse_resource(write(tmp_path, "a.md", GOOD.format(id="x/a")))
    assert (r.id, r.kind, r.version, r.summary) == ("x/a", "knowledge", "2", "A summary.")
    assert r.body.startswith("# Body") and len(r.sha256) == 64


@pytest.mark.parametrize(
    "text, message",
    [
        ("no front matter", "must start with '---'"),
        ("---\nid: a\n", "not closed"),
        ("---\nid: a\n---\n", "missing title"),
        (GOOD.format(id="a").replace("kind: knowledge", "kind: gossip"), "kind must be one of"),
        ("---\njust words\n---\n", "not 'key: value'"),
    ],
)
def test_parse_errors(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ResourceError, match=message):
        parse_resource(write(tmp_path, "bad.md", text))


def test_duplicate_ids_across_directories(tmp_path: Path) -> None:
    write(tmp_path / "one", "a.md", GOOD.format(id="dup"))
    write(tmp_path / "two", "b.md", GOOD.format(id="dup"))
    with pytest.raises(ResourceError, match="defined twice"):
        discover([tmp_path / "one", tmp_path / "two"])


def test_select_pinned_and_catalog(tmp_path: Path) -> None:
    for rid in ("game/controls", "gen1/types", "gen1/moves"):
        write(tmp_path, rid.replace("/", "_") + ".md", GOOD.format(id=rid))
    available = discover([tmp_path])
    catalog, problems = select(available, ["game/controls"], ["gen1/*", "game/*"])
    assert problems == []
    assert [r.id for r in catalog.pinned] == ["game/controls"]
    assert [r.id for r in catalog.catalog] == ["gen1/moves", "gen1/types"]  # pinned not repeated
    assert catalog.get("gen1/types") is not None
    assert {r["selection"] for r in catalog.records()} == {"pinned", "catalog"}


def test_select_problems(tmp_path: Path) -> None:
    write(tmp_path, "a.md", GOOD.format(id="a"))
    _, problems = select(discover([tmp_path]), ["nope"], ["zzz/*"])
    assert any("unknown resource 'nope'" in p for p in problems)
    assert any("'zzz/*' matches no resource" in p for p in problems)


def test_pokemon_resources_parse() -> None:
    root = Path(__file__).resolve().parents[2] / "src" / "dunsparce" / "games" / "pokemon_red"
    found = discover([root / "resources"])
    assert set(found) == {"pokemon_red/controls", "gen1/overworld", "gen1/type-chart"}
    assert found["gen1/type-chart"].scope == "generation:1"
