"""N6: routing with move_to, on the grid-world fake with the stub model (no ROM)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from test_navmap import Player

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


def test_a_block_stops_the_walk_and_the_next_move_to_goes_around(workdir: Path) -> None:
    # Nothing is known yet, so the first route is the short one, through the wall at (3, 2).
    out = run(workdir, [("move_to", {"x": 4, "y": 2})] * 2, steps=2)
    first, second = steps_of(out)
    assert first["action"] == {"name": "walk", "args": {"buttons": ["RIGHT", "RIGHT"]}}
    assert position(first) == (0, 2, 2)
    assert second["action"]["name"] == "walk"
    assert second["action"]["args"]["buttons"][0] != "RIGHT"
    assert position(second) == (0, 4, 2)
    results = tool_results(out)
    assert results[0].startswith("Blocked: the cell at x=3, y=2 could not be entered.")
    assert first["info"]["move_to"]["walk"]["target"] == [4, 2]
    manifest = json.loads((out / "run.json").read_text())
    assert {"name": "move_to", "level": "macro", "via": "walk"} in manifest["assistance"]["actions"]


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
    out = run(workdir, [("move_to", {"x": 8, "y": 1}), ("move_to", {"x": 8, "y": 1})], 2, 4)
    first, second = steps_of(out)
    assert len(first["action"]["args"]["buttons"]) == 4
    assert "Walked the first 4 of 7 steps" in tool_results(out)[0]
    assert position(second)[1:] == (8, 1)


def test_move_to_needs_the_walk_action() -> None:
    raw = load_toml(ROOT / "experiments" / "gridworld_llm_stub.toml")
    raw["observation"] = {"parts": ["screen", "nav"]}
    raw["agent"]["navigation"] = {"move_to": True}
    with pytest.raises(ConfigError) as err:
        assemble(raw)
    assert any("'walk' action" in p for p in err.value.problems)


# -- the router alone ---------------------------------------------------------------------


def test_routes_down_a_ledge_and_never_up_it_once_blocked() -> None:
    p = Player()
    p.act("DOWN", "DOWN", "DOWN")  # (2, 4), then the jump to (2, 6)
    route = p.map.route(0, (2, 4), (2, 6), DEFAULT_COSTS)
    assert route == [(0, 1)]  # one press: the jump
    p.act("UP", "UP")  # turned, then blocked by the ledge
    back = p.map.route(0, (2, 6), (2, 4), DEFAULT_COSTS)
    assert back is not None
    cells, x, y = [], 2, 6
    for dx, dy in back:
        x, y = x + dx, y + dy
        cells.append((x, y))
    assert (2, 5) not in cells
    assert (x, y) == (2, 4)
