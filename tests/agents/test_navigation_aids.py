"""The LLM agent's navigation aids (N3 onwards), on the grid-world fake with the stub model."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from dunsparce.cli import main
from dunsparce.core.config import ConfigError, assemble, load_toml

ROOT = Path(__file__).resolve().parents[2]
STUB = "experiments/gridworld_llm_stub.toml"


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def latest(workdir: Path) -> Path:
    return max((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)


def run(workdir: Path, *sets: str) -> Path:
    args = ["run", STUB]
    for item in sets:
        args += ["--set", item]
    assert main(args) == 0
    return latest(workdir)


def requests(run_dir: Path) -> list[Any]:
    lines = (run_dir / "agent" / "exchanges.jsonl").read_text().splitlines()
    return [_untimed(json.loads(line)["request"]) for line in lines]


def _untimed(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _untimed(v) for k, v in value.items() if k not in TIMING}
    if isinstance(value, list):
        return [_untimed(v) for v in value]
    return value


def user_text(request: list[Any]) -> str:
    """The text of the newest user message."""
    parts = request[-1]["parts"]
    out = []
    for part in parts:
        if part.get("part_kind") == "user-prompt":
            content = part["content"]
            out += (
                [c for c in content if isinstance(c, str)]
                if isinstance(content, list)
                else [content]
            )
    return "\n".join(out)


TIMING = {"timestamp", "request_timestamp", "duration"}
NAV = 'observation.parts=["screen", "nav"]'


def test_position_line_each_turn(workdir: Path) -> None:
    run_dir = run(workdir, NAV, "agent.navigation.position=true")
    reqs = requests(run_dir)
    assert "Your position: Area 0, x=2, y=2, facing down." in user_text(reqs[0])
    assert "Your position: Area 0, x=2, y=1, facing up." in user_text(reqs[1])
    system = reqs[0][0]["parts"][0]["content"]
    assert "x grows to the right and y grows downward" in system
    assert "arbitrary labels" in system
    data = json.loads((run_dir / "run.json").read_text())
    assert data["assistance"]["navigation"]["position"] is True
    assert data["assistance"]["observation"]["nav"] == {"kind": "json", "visibility": "privileged"}


def test_the_shown_line_is_recorded_for_the_viewer(workdir: Path) -> None:
    from dunsparce.tools.runs import load_run
    from dunsparce.tools.view import write_view

    run_dir = run(workdir, NAV, "agent.navigation.position=true")
    steps = load_run(run_dir).steps
    assert steps[0]["info"]["navigation"] == {"position": "Area 0, x=2, y=2, facing down."}
    html = write_view(load_run(run_dir)).read_text()
    assert "Navigation shown to the model" in html


def test_the_nav_part_is_never_shown_raw(workdir: Path) -> None:
    run_dir = run(workdir, NAV, "agent.navigation.position=true")
    for request in requests(run_dir):
        text = json.dumps(request)
        assert '"cells"' not in text and "nav:" not in text


def test_switch_off_gives_byte_identical_requests(workdir: Path) -> None:
    plain = requests(run(workdir))
    with_part = requests(run(workdir, NAV))
    assert plain == with_part
    data = json.loads((latest(workdir) / "run.json").read_text())
    assert "navigation" not in data["assistance"]


def test_navigation_needs_the_nav_part() -> None:
    raw = load_toml(ROOT / STUB)
    raw["agent"]["navigation"] = {"position": True}
    with pytest.raises(ConfigError) as err:
        assemble(raw)
    assert any("needs observation part 'nav'" in p for p in err.value.problems)


def test_the_nav_part_needs_the_capability() -> None:
    raw = load_toml(ROOT / "experiments" / "fake_llm_stub.toml")
    raw["observation"] = {"parts": ["screen", "nav"]}
    with pytest.raises(ConfigError) as err:
        assemble(raw)
    assert any("navigation capability" in p and "'counter'" in p for p in err.value.problems)


@pytest.mark.parametrize(
    "navigation, message",
    [
        ({"posiiton": True}, "unknown keys"),
        ({"position": "yes"}, "true or false"),
        ({"map_width": 20}, "odd"),
        ({"costs": {"stood": 0}}, "positive integer"),
    ],
)
def test_bad_navigation_options(navigation: dict, message: str) -> None:
    raw = load_toml(ROOT / STUB)
    raw["agent"]["navigation"] = navigation
    raw["observation"] = {"parts": ["screen", "nav"]}
    with pytest.raises(ConfigError) as err:
        assemble(raw)
    assert any(message in p for p in err.value.problems)
