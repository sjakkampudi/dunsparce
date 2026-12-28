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
