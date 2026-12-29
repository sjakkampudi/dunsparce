"""Component names to import paths. A dotted path ("pkg.mod:Class") is accepted anywhere a
name is, which is the whole out-of-tree extension story for now.

Values are strings so that the core never imports a component module at import time.
"""

from __future__ import annotations

import importlib

REGISTRY: dict[str, dict[str, str]] = {
    "emulator": {
        "fake": "dunsparce.testing.fake:FakeEmulator",
        "gridworld": "dunsparce.testing.gridworld:GridEmulator",
        "pyboy": "dunsparce.emulators.pyboy:PyBoyEmulator",
    },
    "game": {
        "counter": "dunsparce.testing.fake:CounterGame",
        "gridworld": "dunsparce.testing.gridworld:GridGame",
        "pokemon_red": "dunsparce.games.pokemon_red.game:PokemonRed",
    },
    "observation": {
        "screen": "dunsparce.observations.screen:ScreenObservation",
        "nav": "dunsparce.observations.nav:NavObservation",
    },
    "actions": {
        "controller": "dunsparce.actions.controller:ControllerActions",
    },
    "agent": {
        "random": "dunsparce.agents.random:RandomAgent",
        "scripted": "dunsparce.agents.scripted:ScriptedAgent",
        "llm": "dunsparce.agents.llm:LLMAgent",
    },
}


class UnknownComponent(LookupError):
    pass


def resolve(kind: str, name: str) -> type:
    """Return the class registered as `name` for `kind`, or the class at a dotted path."""
    table = REGISTRY[kind]
    target = table.get(name)
    if target is None and ":" in name:
        target = name
    if target is None:
        known = ", ".join(sorted(table)) or "none"
        raise UnknownComponent(f"unknown {kind} type {name!r} (known: {known})")
    module_name, _, attr = target.partition(":")
    try:
        module = importlib.import_module(module_name)
        return getattr(module, attr)
    except (ImportError, AttributeError) as exc:
        raise UnknownComponent(f"cannot load {kind} {name!r} from {target}: {exc}") from exc
