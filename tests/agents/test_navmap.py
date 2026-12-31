"""N5: the map learned from play, on the grid-world fake (no ROM)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from dunsparce.agents.llm import LLMAgent
from dunsparce.agents.navmap import STUB, NavMap
from dunsparce.cli import main
from dunsparce.core.navigation import ActionReport, PressRecord, classify
from dunsparce.testing.gridworld import GridEmulator, GridGame

ROOT = Path(__file__).resolve().parents[2]
GAME = GridGame()


class Player:
    """Drives the grid world and feeds the map one action at a time, as the agent would."""

    def __init__(self) -> None:
        self.emu = GridEmulator()
        self.emu.load(b"")
        self.map = NavMap(min_evidence=2)
        self.map.update(GAME.nav(self.emu), None)

    def act(self, *buttons: str) -> list[str | None]:
        presses = []
        for button in buttons:
            before = GAME.nav(self.emu)
            self.emu.run(1, held=[button])
            self.emu.run(1)
            presses.append(classify(button, before, GAME.nav(self.emu)))
        self.map.update(GAME.nav(self.emu), ActionReport(tuple(presses), len(presses)))
        return [p.outcome for p in presses]

    def at(self, x: int, y: int, area: int = 0) -> str:
        return self.map.symbol(area, x, y, self.map.guesses())

    def render(self) -> str:
        return self.map.render(GAME.nav(self.emu), 21, 17)


def test_bumps_and_moves_mark_the_cells() -> None:
    p = Player()
    assert p.at(2, 2) == "."  # the start cell is stood on
    assert p.at(5, 5) == "?"  # seen, nothing tried yet
    assert p.at(30, 30) == " "  # never seen
    assert p.act("UP", "UP") == ["moved", "blocked"]
    assert p.at(2, 1) == "." and p.at(2, 0) == "#"
    # One bump on a kind is not enough to guess about other cells of it.
    assert p.at(3, 0) == "?"
    assert p.act("LEFT", "UP", "UP") == ["moved", "blocked", "blocked"]
    assert p.at(1, 0) == "#"
    # Two bumps on wall-looking cells: untried ones of that kind are guessed as blocking.
    assert p.at(3, 0) == "x" and p.at(0, 3) == "x"
    # Floor: entered three times (start cell aside), never blocked.
    assert p.at(4, 1) == "+"
    rendered = p.render()
    assert rendered.startswith("Map learned from your moves (area 0;")
    assert "Known exits from this area: none yet." in rendered


def test_a_ledge_is_entered_one_way() -> None:
    p = Player()
    assert p.act("DOWN", "DOWN") == ["moved", "moved"]  # (2, 4); the next DOWN jumps
    assert p.act("DOWN") == ["moved"]
    assert GAME.nav(p.emu).y == 6
    assert p.at(2, 5) == "."  # entered, not stood on
    assert p.act("UP", "UP") == ["blocked", "blocked"]
    assert p.at(2, 5) == "%"


def test_standing_on_a_once_blocked_cell_clears_it() -> None:
    p = Player()
    # Something was in the way at (2, 3) once.
    p.map.update(None, ActionReport((PressRecord("DOWN", "blocked", (0, 2, 2), (0, 2, 2)),), 1))
    assert p.at(2, 3) == "#"
    assert p.act("DOWN") == ["moved"]
    assert p.at(2, 3) == "."
    assert p.map.areas[0][(2, 3)].blocked == set()


def test_the_door_is_an_exit_once_used() -> None:
    p = Player()
    p.act("RIGHT")  # wall at (3, 2): blocked
    p.act("DOWN", "DOWN", "DOWN", "DOWN")  # (2, 4), jump to (2, 6), (2, 7)
    p.act("RIGHT", "RIGHT", "RIGHT", "UP", "DOWN")  # (5, 7) is the door: inside at (3, 3)
    assert GAME.nav(p.emu).area == 1
    inside = p.render()
    assert "arrived at x=3, y=3 from area 0 (left from x=4, y=7 going right)" in inside
    exits = p.map.area_exits(0)
    assert [(e.x, e.y, e.direction, e.to_area, e.to_x, e.to_y) for e in exits] == [
        (4, 7, (1, 0), 1, 3, 3)
    ]
    assert p.at(4, 7) == ">"


def test_save_then_load_gives_the_same_map() -> None:
    p = Player()
    p.act("UP", "UP", "LEFT", "UP", "UP")
    p.act("DOWN", "DOWN", "DOWN", "DOWN", "DOWN")
    copy = NavMap.from_json(json.loads(json.dumps(p.map.to_json())))
    assert copy.to_json() == p.map.to_json()
    state = GAME.nav(p.emu)
    assert copy.render(state, 21, 17) == p.map.render(state, 21, 17)


# -- in the LLM agent, with the stub model ------------------------------------------------


STUB_RUN = """
scenario = "gridworld/door"
seed = 0
[emulator]
type = "gridworld"
[observation]
parts = ["screen", "nav"]
[actions]
type = "controller"
max_sequence = 10
[agent]
type = "llm"
model = "stub"
history_turns = 4
image_turns = 2
[agent.navigation]
map = true
[agent.stub]
price = 0.0001
{script}
[limits]
steps = 12
spend_usd = 0.01
[trace]
checkpoint_every = 3
"""
MOVES = [["UP", "UP"], ["LEFT", "UP"], ["RIGHT", "RIGHT"], ["UP"], ["DOWN", "DOWN"], ["LEFT"]]


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    script = "".join(
        f'[[agent.stub.script]]\nthought = "move {i}"\ntool = "press_buttons"\n'
        f"args = {{ buttons = {json.dumps(b)} }}\n"
        for i, b in enumerate(MOVES * 2)
    )
    (tmp_path / "experiments" / "grid_map.toml").write_text(STUB_RUN.format(script=script))
    monkeypatch.chdir(tmp_path)
    return tmp_path


def new_run(workdir: Path, *args: str) -> Path:
    before = set((workdir / "runs").iterdir()) if (workdir / "runs").exists() else set()
    assert main(["run", *args]) == 0
    (run,) = set((workdir / "runs").iterdir()) - before
    return run


TIMING = {"timestamp", "request_timestamp", "duration"}


def _untimed(value):
    if isinstance(value, dict):
        return {k: _untimed(v) for k, v in value.items() if k not in TIMING}
    if isinstance(value, list):
        return [_untimed(v) for v in value]
    return value


def requests(run: Path) -> list[str]:
    return [
        json.dumps(_untimed(json.loads(line)["request"]))
        for line in (run / "agent" / "exchanges.jsonl").read_text().splitlines()
    ]


def final_map(run: Path) -> dict:
    last = max((run / "checkpoints").glob("*.agent"))
    return json.loads(last.read_text())["navmap"]


def test_only_the_newest_turn_carries_the_map(workdir: Path) -> None:
    run = new_run(workdir, "experiments/grid_map.toml")
    reqs = requests(run)
    assert all(r.count("Map learned from your moves") == 1 for r in reqs)
    assert STUB not in reqs[0] and STUB in reqs[2]
    manifest = json.loads((run / "run.json").read_text())
    assert manifest["assistance"]["navigation"]["map"] is True
    assert manifest["assistance"]["memory"]["learned_map"]["min_evidence"] == 2
    steps = [json.loads(line) for line in (run / "events.jsonl").read_text().splitlines()]
    shown = [s["info"]["navigation"]["map"] for s in steps if s.get("type") == "step"]
    assert len(shown) == 12 and "#" in shown[-1]
    system = json.loads(reqs[0])[0]["parts"][0]["content"]
    assert "built only from your own moves" in system


def test_an_interrupted_and_resumed_run_ends_with_the_same_map(
    workdir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = new_run(workdir, "experiments/grid_map.toml")
    original = LLMAgent.act
    calls = {"n": 0}

    def act(self, obs):
        calls["n"] += 1
        if calls["n"] == 8:
            raise KeyboardInterrupt
        return original(self, obs)

    monkeypatch.setattr(LLMAgent, "act", act)
    broken = new_run(workdir, "experiments/grid_map.toml")
    monkeypatch.undo()
    monkeypatch.chdir(workdir)
    assert main(["resume", str(broken)]) == 0
    assert final_map(broken) == final_map(whole)
    assert requests(broken)[-1] == requests(whole)[-1]
