import asyncio

import pytest
from pydantic_ai import BinaryContent
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from dunsparce.agent import play_to_lab, save_run
from dunsparce.red_view import describe_screen
from dunsparce.starter import OAKS_LAB, new_game, position, walk
from dunsparce.viewer import load

ROUTE = [
    *[("up", 5), ("right", 3)],  # stairs
    *[("down", 5), ("left", 4), ("down", 2)],  # front door
    *[("right", 5), ("up", 5)],  # the grass, where Oak takes over
]


def play(emulator, respond, **kwargs):
    lines = []
    kwargs.setdefault("view", "screen")
    result = asyncio.run(
        play_to_lab(emulator, FunctionModel(respond), log=lines.append, **kwargs)
    )
    return result, lines


def press(button):
    return ModelResponse([ToolCallPart("press_buttons", {"buttons": [button]})])


def test_scripted_player_reaches_the_lab_using_only_the_tools(red, tmp_path):
    """The whole loop without a real model: the goal is reachable through the tools, and
    success is detected from the game."""
    new_game(red)
    steps = [direction for direction, tiles in ROUTE for _ in range(tiles)]
    last = [position(red)]

    def respond(messages, info):
        now = position(red)
        if now != last[0] and steps:
            if now[0] != last[0][0]:
                red.wait(90)
                now = position(red)
            steps.pop(0)
        last[0] = now
        return press(steps[0] if steps else "b")

    result, lines = play(red, respond, max_steps=200, view="text")

    assert result.reached, (result.reason, position(red), steps)
    assert position(red)[0] == OAKS_LAB
    assert len(lines) == result.usage.requests
    save_run(result, tmp_path / "run")
    assert (tmp_path / "run" / "replay.gif").stat().st_size > 0
    assert (tmp_path / "run" / "messages.json").stat().st_size > 0
    # Kept even without --explore, and dated so the viewer can show it turn by turn.
    journal = load(tmp_path / "run")["journal"]
    assert any(e["kind"] == "used" and e["place"] == "Red's house 1F" for e in journal)
    assert 0 < journal[-1]["turn"] <= len(lines)


def test_claiming_success_does_not_count(emulator):
    result, _ = play(emulator, lambda messages, info: ModelResponse([TextPart("In!")]))
    assert not result.reached
    assert result.reason == "the model stopped playing"


def test_nudges_keep_it_playing_a_limited_number_of_times(emulator, tmp_path):
    seen = []

    def respond(messages, info):
        seen.append(str(messages[-1].parts[-1].content))
        return ModelResponse([TextPart("I'm stuck. Can you help?")])

    result, _ = play(emulator, respond, nudges=2)
    assert len(seen) == 3
    assert all("Nobody is here" in prompt for prompt in seen[1:])
    assert result.nudges == 2
    save_run(result, tmp_path / "run")
    outcomes = [turn["outcome"]["text"] for turn in load(tmp_path / "run")["turns"]]
    assert outcomes == [*["Did not act, and was asked to go on"] * 2, "Stopped playing"]
    assert result.reason == "the model stopped playing"


def test_stops_at_the_step_limit(emulator):
    result, _ = play(emulator, lambda messages, info: press("a"), max_steps=3)
    assert not result.reached
    assert "request_limit" in result.reason
    assert result.usage.requests == 3


@pytest.mark.parametrize("view", ["text", "screen"])
def test_moves_return_the_chosen_view(red, view):
    new_game(red)
    result, _ = play(red, lambda messages, info: press("up"), max_steps=1, view=view)
    start = result.messages[0].parts[-1].content[1]
    assert isinstance(start, str if view == "text" else BinaryContent)
    (part,) = result.messages[-1].parts
    seen = part.content[1]
    assert isinstance(seen, str if view == "text" else BinaryContent)


def test_an_api_error_keeps_the_run_so_far(emulator):
    def respond(messages, info):
        if len(messages) > 1:
            raise ModelHTTPError(529, "test")
        return press("a")

    result, _ = play(emulator, respond)
    assert not result.reached
    assert "529" in result.reason
    assert len(result.messages) == 3


def test_an_api_error_on_the_first_call_is_raised(emulator):
    def respond(messages, info):
        raise ModelHTTPError(401, "test")

    with pytest.raises(ModelHTTPError):
        play(emulator, respond)


def test_a_press_through_a_door_returns_the_new_map(red):
    """The game changes the map number before the position and the drawing. A view taken in
    between mixes two maps, which confused the first real runs."""
    new_game(red)
    walk(red, ("up", 5), ("right", 2))

    def respond(messages, info):
        return ModelResponse(
            [ToolCallPart("press_buttons", {"buttons": ["right", "down"]})]
        )

    result, _ = play(red, respond, max_steps=1, view="text")

    (part,) = result.messages[-1].parts
    assert part.content[1].startswith("Red's house 1F, x=7 y=2")  # "down" was not lost
    red.wait(120)
    assert part.content[1] == describe_screen(red.pyboy)


@pytest.mark.parametrize("rooms", [1, 2])
def test_every_view_matches_the_loaded_map(red, rooms):
    """Through the stairs, and through the front door."""
    new_game(red)
    path = ["up"] * 5 + ["right"] * 3
    if rooms == 2:
        path += ["down"] * 6 + ["left"] * 5 + ["down"]
    views = []

    def respond(messages, info):
        return press(path[len(messages) // 2])

    result, _ = play(red, respond, max_steps=len(path), view="text")
    for message in result.messages[2::2]:
        views += [part.content[1].splitlines() for part in message.parts]
    # The player is always drawn in the middle, and the first map shown is the bedroom.
    assert all(view[5][4] == "@" for view in views)
    assert views[-1][0].startswith("Red's house 1F" if rooms == 1 else "Pallet Town")
    if rooms == 2:
        assert any("standing on a D" in view[0] for view in views)
        assert views[-1][4] == "..S#D##..."
