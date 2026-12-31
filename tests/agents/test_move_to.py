"""N6: routing with move_to, on the grid-world fake with the stub model (no ROM)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from test_navmap import GAME, Player

from dunsparce.agents.navigation import DEFAULT_COSTS
from dunsparce.cli import main
from dunsparce.core.config import ConfigError, assemble, load_toml
from dunsparce.tools.runs import load_run

ROOT = Path(__file__).resolve().parents[2]

RUN = """
scenario = "gridworld/door"
seed = 0
[emulator]
type = "gridworld"
[observation]
parts = ["screen", "nav"]
[actions]
type = "controller"
walk = true
max_walk = {max_walk}
[agent]
type = "llm"
model = "stub"
history_turns = 4
image_turns = 2
[agent.navigation]
move_to = true
map = true
[agent.stub]
price = 0.0001
{script}
[limits]
steps = {steps}
spend_usd = 0.01
"""


def script(*entries: tuple[str, dict[str, Any]]) -> str:
    return "".join(
        f'[[agent.stub.script]]\nthought = "{tool} {i}"\ntool = "{tool}"\n'
        f"args = {json.dumps(args).replace(':', ' =')}\n"
        for i, (tool, args) in enumerate(entries)
    )


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run(workdir: Path, entries: list, steps: int, max_walk: int = 30) -> Path:
    path = workdir / "experiments" / "move_to.toml"
    path.write_text(RUN.format(script=script(*entries), steps=steps, max_walk=max_walk))
    before = set((workdir / "runs").iterdir()) if (workdir / "runs").exists() else set()
    assert main(["run", str(path)]) == 0
    (out,) = set((workdir / "runs").iterdir()) - before
    return out


def steps_of(run_dir: Path) -> list[dict]:
    return load_run(run_dir).steps


def tool_results(run_dir: Path) -> list[str]:
    """The answers to the model's move_to calls, in order."""
    out = []
    for line in (run_dir / "agent" / "exchanges.jsonl").read_text().splitlines():
        for message in json.loads(line)["request"]:
            for part in message.get("parts", []):
                if part.get("part_kind") == "tool-return" and part["tool_name"] == "move_to":
                    out.append(part["content"])
    return list(dict.fromkeys(out))  # the history repeats them


def position(step: dict) -> tuple[int, int, int]:
    state = step["game_state"]
    return state["area"], state["x"], state["y"]


# Down over the ledge at (2, 5), round by column 8 and along the grass of row 4, and down
# over the ledge at (4, 5): ledge cells have now been entered twice, always going down.
LEARN_THE_LEDGES = [
    ("press_buttons", {"buttons": ["DOWN", "DOWN", "DOWN"]}),  # (2, 6)
    ("press_buttons", {"buttons": ["RIGHT"] * 6 + ["UP", "UP"]}),  # (8, 4)
    ("press_buttons", {"buttons": ["LEFT"] * 4 + ["DOWN"]}),  # (4, 4), jump to (4, 6)
]


def test_a_block_stops_the_walk_and_the_next_move_to_goes_around(workdir: Path) -> None:
    # Ledge cells look walkable (entered twice), so the first route goes straight up over the
    # ledge at (4, 5) and is blocked; the second goes round by the grass at (5, 5).
    out = run(workdir, [*LEARN_THE_LEDGES, *[("move_to", {"x": 4, "y": 4})] * 2], steps=5)
    first, second = steps_of(out)[3:]
    assert first["action"] == {"name": "walk", "args": {"buttons": ["UP", "UP"]}}
    assert position(first) == (0, 4, 6)
    assert second["action"] == {
        "name": "walk",
        "args": {"buttons": ["RIGHT", "UP", "UP", "LEFT"]},
    }
    assert position(second) == (0, 4, 4)
    results = tool_results(out)
    assert results[0].startswith("Blocked: the cell at x=4, y=5 could not be entered.")
    assert first["info"]["move_to"]["walk"]["target"] == [4, 4]
    manifest = json.loads((out / "run.json").read_text())
    assert {"name": "move_to", "level": "macro", "via": "walk"} in manifest["assistance"]["actions"]


def test_no_route_over_unknown_ground(workdir: Path) -> None:
    # Nothing has been walked yet: the floor at (4, 2) is in view, but no route to it is known.
    out = run(
        workdir,
        [("move_to", {"x": 4, "y": 2}), ("press_buttons", {"buttons": ["UP"]})],
        steps=1,
    )
    (step,) = steps_of(out)
    assert step["action"]["name"] == "press_buttons"
    assert step["info"]["move_to"]["error"].startswith("Not run: no route to x=4, y=2 is known")


def test_the_walk_reaches_a_target_around_a_wall_and_replays(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = run(
        workdir,
        [
            ("press_buttons", {"buttons": ["UP", "UP"]}),  # learn: floor enters, wall blocks
            ("press_buttons", {"buttons": ["LEFT", "UP", "UP"]}),
            ("move_to", {"x": 4, "y": 3}),
            ("move_to", {"x": 5, "y": 6}),
        ],
        steps=4,
    )
    steps = steps_of(out)
    assert position(steps[2]) == (0, 4, 3)
    assert "Arrived at x=4, y=3." in tool_results(out)[0]
    capsys.readouterr()
    assert main(["replay", str(out)]) == 0
    assert "verified 4 steps" in capsys.readouterr().out


def test_no_route_answers_without_acting(workdir: Path) -> None:
    out = run(
        workdir,
        [("move_to", {"x": 2, "y": 2}), ("press_buttons", {"buttons": ["UP"]})],
        steps=1,
    )
    (step,) = steps_of(out)
    assert step["action"]["name"] == "press_buttons"
    assert step["info"]["move_to"]["error"] == "Not run: you are already at x=2, y=2."


def test_a_long_route_is_cut(workdir: Path) -> None:
    learn = ("press_buttons", {"buttons": ["UP", "DOWN"]})  # the floor is walkable
    out = run(workdir, [learn, *[("move_to", {"x": 6, "y": 1})] * 2], 3, 4)
    first, second = steps_of(out)[1:]
    assert len(first["action"]["args"]["buttons"]) == 4
    assert "Walked the first 4 of 5 steps" in tool_results(out)[0]
    assert position(second)[1:] == (6, 1)


def test_move_to_needs_the_walk_action() -> None:
    raw = load_toml(ROOT / "experiments" / "gridworld_llm_stub.toml")
    raw["observation"] = {"parts": ["screen", "nav"]}
    raw["agent"]["navigation"] = {"move_to": True}
    with pytest.raises(ConfigError) as err:
        assemble(raw)
    assert any("'walk' action" in p for p in err.value.problems)


# -- the router alone ---------------------------------------------------------------------


def GAME_AREA(p: Player) -> int:
    return GAME.nav(p.emu).area


def cells_on(start: tuple[int, int], route: list) -> list[tuple[int, int]]:
    cells, (x, y) = [], start
    for dx, dy in route:
        x, y = x + dx, y + dy
        cells.append((x, y))
    return cells


def test_routes_down_a_ledge_and_never_up_it_once_blocked() -> None:
    p = Player()
    p.act("DOWN", "DOWN", "DOWN")  # (2, 4), then the jump to (2, 6)
    route = p.map.route(0, (2, 4), (2, 6), DEFAULT_COSTS)
    assert route == [(0, 1)]  # one press: the jump
    p.act("UP", "UP")  # a turn into the ledge, then a bump: both blocks
    assert p.map.route(0, (2, 6), (2, 4), DEFAULT_COSTS) is None  # no other way known yet
    p.act(*["RIGHT"] * 6, "UP", "UP", "UP", "UP", "UP", *["LEFT"] * 6)  # round to (2, 1)
    back = p.map.route(0, (2, 6), (2, 4), DEFAULT_COSTS)
    assert back is not None
    cells = cells_on((2, 6), back)
    assert (2, 5) not in cells and cells[-1] == (2, 4)


def test_routes_use_only_cells_known_or_guessed_walkable() -> None:
    p = Player()
    # Seen but never walked: no kind is known to be walkable yet, so no route.
    assert p.map.route(0, (2, 2), (2, 4), DEFAULT_COSTS) is None
    p.act("UP", "DOWN")  # floor entered twice: untried floor is now guessed walkable
    route = p.map.route(0, (2, 2), (2, 4), DEFAULT_COSTS)
    assert route == [(0, 1), (0, 1)]
    # Never through the grass, a kind never entered, though it is the short way.
    p.act("DOWN", "DOWN")  # (2, 4)
    detour = p.map.route(0, (2, 4), (8, 4), DEFAULT_COSTS)
    assert detour is None or not {(4, 4), (5, 4), (6, 4), (7, 4)} & set(cells_on((2, 4), detour))
    # A seen destination may itself be untried: the grass cell next to the start of row 4.
    p.act("UP", "RIGHT", "RIGHT", "DOWN")  # (2, 3), (3, 3) is a wall: stays; then (2, 4)
    assert p.map.route(0, (2, 4), (2, 5), DEFAULT_COSTS) == [(0, 1)]  # the ledge, untried
    # Never off the seen part of the area.
    assert p.map.route(0, (2, 4), (40, 40), DEFAULT_COSTS) is None


def test_an_exit_does_not_make_the_cell_beyond_it_walkable() -> None:
    p = Player()
    p.act("DOWN", "DOWN", "DOWN")  # (2, 6)
    p.act("DOWN", "RIGHT", "RIGHT", "RIGHT")  # (2, 7), then (5, 7) is the door: inside
    assert GAME_AREA(p) == 1
    assert not p.map.areas[0][(5, 7)].entered  # recorded as an exit, not as a walked cell
    assert p.map.area_exits(0)[0].to_area == 1
