import asyncio

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from dunsparce.agent import play_to_lab, save_run
from dunsparce.viewer import load, write_index

UNSAFE = "</script><script>alert(1)</script>"


@pytest.fixture
def folder(emulator, tmp_path):
    """A recorded run of three turns: a move, a rejected call, and giving up."""
    replies = [
        [TextPart(UNSAFE), ToolCallPart("press_buttons", {"buttons": ["a", "b"]})],
        [ToolCallPart("wait", {"frames": 0})],
        [TextPart("I give up")],
    ]

    def respond(messages, info):
        return ModelResponse(replies[len(messages) // 2])

    result = asyncio.run(
        play_to_lab(emulator, FunctionModel(respond), view="screen", log=lambda _: None)
    )
    save_run(result, tmp_path / "agent" / "first")
    return tmp_path / "agent" / "first"


def test_a_run_is_rebuilt_turn_by_turn(folder):
    run = load(folder)
    assert (run["view"], run["reached"], run["presses"]) == ("screen", False, 2)
    assert [turn["thought"] for turn in run["turns"]] == [UNSAFE, "", "I give up"]
    assert run["turns"][0]["actions"] == [
        {"tool": "press_buttons", "args": {"buttons": ["a", "b"]}}
    ]
    assert run["turns"][1]["shown"][0]["text"] == "Pressed a, b"
    assert "image" in run["turns"][1]["shown"][1]
    assert run["turns"][2]["shown"][0]["label"] == "wait (rejected)"
    assert run["jumps"] == [{"turn": 2, "label": "rejected", "kind": "rejected"}]


def test_unchanged_screens_keep_their_own_turn(folder):
    """The start and both tool turns. The GIF merges them, as nothing moves here."""
    assert len(load(folder)["screens"]) == 3


def test_runs_saved_before_run_json_still_load(folder):
    (folder / "run.json").unlink()
    run = load(folder)
    assert run["view"] == "screen"
    assert run["goal"].startswith("You are in your bedroom")
    assert not run["reached"]


def test_pages_are_written_and_model_text_cannot_break_out(folder):
    index = write_index(folder.parent)
    assert "first/viewer.html" in index.read_text()
    page = (folder / "viewer.html").read_text()
    assert "/*DATA*/null" not in page
    assert "alert(1)" in page
    assert UNSAFE not in page
