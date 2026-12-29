"""The core must stay game-, emulator-, agent- and provider-agnostic."""

from __future__ import annotations

import ast
from pathlib import Path

CORE = Path(__file__).resolve().parents[2] / "src" / "dunsparce" / "core"
FORBIDDEN = (
    "pyboy",
    "pydantic_ai",
    "dunsparce.games",
    "dunsparce.emulators",
    "dunsparce.agents",
    "dunsparce.testing",
    "dunsparce.actions",
    "dunsparce.observations",
)


def imported_modules(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_core_imports_no_components() -> None:
    files = sorted(CORE.glob("*.py"))
    assert files, "core package not found"
    violations = [
        f"{path.name} imports {name}"
        for path in files
        for name in imported_modules(path)
        if any(name == f or name.startswith(f + ".") for f in FORBIDDEN)
    ]
    assert violations == []


# -- the modularity rule for navigation (docs/NAVIGATION_PLAN.md) ---------------------------

SRC = CORE.parent
GAME_SPECIFIC = SRC / "games" / "pokemon_red"
# Generic navigation code, which must work for any game offering the contract.
GENERIC_NAVIGATION = [
    SRC / "core" / "navigation.py",
    SRC / "actions" / "controller.py",
    SRC / "observations" / "nav.py",
    SRC / "observations" / "screen.py",
    SRC / "agents" / "navigation.py",
    SRC / "agents" / "navmap.py",
    SRC / "agents" / "llm.py",
]
# Words that would tie generic code to one game (prompt text included).
GAME_WORDS = ("pokemon", "pokémon", "tileset", "map id", "map_id", "16 pixels", "10x9")
# Fake machines and homebrew ROMs define their own memory; they are not game addresses.
OWN_MEMORY = {SRC / "testing" / "homebrew.py"}


def test_only_games_import_games() -> None:
    violations = [
        f"{path.relative_to(SRC)} imports {name}"
        for path in sorted(SRC.rglob("*.py"))
        if SRC / "games" not in path.parents
        for name in imported_modules(path)
        if name == "dunsparce.games" or name.startswith("dunsparce.games.")
    ]
    assert violations == []


def test_generic_navigation_code_names_no_game() -> None:
    for path in GENERIC_NAVIGATION:
        text = path.read_text().lower()
        assert [w for w in GAME_WORDS if w in text] == [], path.name


def test_no_memory_address_outside_the_game_package() -> None:
    """Integer literals in the Game Boy's RAM and I/O range (0x8000-0xFFFF), written in hex,
    may appear only under games/pokemon_red/."""
    violations = []
    for path in sorted(SRC.rglob("*.py")):
        if GAME_SPECIFIC in path.parents or path in OWN_MEMORY:
            continue
        source = path.read_text()
        for node in ast.walk(ast.parse(source)):
            if (
                isinstance(node, ast.Constant)
                and type(node.value) is int
                and 0x8000 <= node.value <= 0xFFFF
            ):
                literal = ast.get_source_segment(source, node) or ""
                if literal.lower().startswith("0x"):
                    violations.append(f"{path.relative_to(SRC)}:{node.lineno} {literal}")
    assert violations == []
