"""Rules that keep every memory read backed by evidence. Most need no ROM."""

import re
from pathlib import Path

import pytest

from dunsparce.cli import ROM_PATH
from dunsparce.evidence import collect, report
from dunsparce.red_memory import Address

ROOT = Path(__file__).parents[1]
EVIDENCE = ROOT / ".claude/skills/verify-dunsparce/features/memory.md"


def test_every_address_has_evidence_for_its_current_value():
    rows = re.findall(
        r"^\| `(\w+)` \| `(0x[0-9A-F]+)` \| .+ \| .+ \|$",
        EVIDENCE.read_text(),
        re.MULTILINE,
    )
    assert {name: int(value, 16) for name, value in rows} == {
        address.name: address.value for address in Address
    }, "run `uv run evidence`, look at the screenshots, then update memory.md"


def test_memory_is_read_in_one_place():
    readers = {
        path.name
        for path in (ROOT / "src").rglob("*.py")
        if re.search(r"\.memory\b(?!`)", path.read_text())
    }
    assert readers == {"red_memory.py"}


def test_memory_matches_the_screen(red, tmp_path):
    checks = collect(ROM_PATH, tmp_path / "evidence")
    assert all(check.ok for check in checks), report(checks)


@pytest.mark.parametrize("name", ["WARP_COUNT", "IS_IN_BATTLE"])
def test_evidence_catches_an_address_off_by_one(red, tmp_path, monkeypatch, name):
    """These two once slipped through."""
    wrong = {a.name: a.value + (a.name == name) for a in Address}
    monkeypatch.setattr("dunsparce.red_memory.Address", type("Wrong", (), wrong))
    checks = collect(ROM_PATH, tmp_path / "evidence")
    assert not all(check.ok for check in checks)
