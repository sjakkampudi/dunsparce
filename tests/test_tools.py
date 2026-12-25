from pydantic_ai import Agent, BinaryContent
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel

from dunsparce.emulator import Emulator
from dunsparce.pokemon_red import GameState
from dunsparce.tools import emulator_tools, red_tools


def run(emulator, *calls):
    """Have a scripted model make these tool calls in one parallel batch."""

    def model(messages, info):
        if len(messages) == 1:
            return ModelResponse([ToolCallPart(name, args) for name, args in calls])
        return ModelResponse([TextPart("done")])

    agent = Agent(
        FunctionModel(model), deps_type=Emulator, toolsets=[emulator_tools, red_tools]
    )
    messages = agent.run_sync("go", deps=emulator).all_messages()
    return messages[2].parts


def test_tools_drive_the_emulator_in_order(emulator):
    before = emulator.snapshot()
    parts = run(
        emulator,
        ("save_state", {"slot": "start"}),
        ("press_buttons", {"buttons": ["a", "b"]}),
        ("wait", {"frames": 10}),
        ("load_state", {"slot": "start"}),
        ("read_game_state", {}),
    )
    results = [p.content for p in parts if isinstance(p, ToolReturnPart)]
    assert results[0] == "Saved 'start'"
    assert [text for text, _ in results[1:4]] == [
        "Pressed a, b",
        "Waited 10 frames",
        "Loaded 'start'",
    ]
    assert all(isinstance(screen, BinaryContent) for _, screen in results[1:4])
    assert isinstance(results[4], GameState)
    assert emulator.snapshot() == before


def test_screenshot_returns_an_image(emulator):
    (part,) = run(emulator, ("screenshot", {}))
    assert isinstance(part.content, BinaryContent)
    assert part.content.media_type == "image/png"


def test_bad_calls_ask_the_model_to_retry(emulator):
    parts = run(
        emulator,
        ("load_state", {"slot": "nope"}),
        ("press_buttons", {"buttons": ["turbo"]}),
        ("wait", {"frames": 0}),
    )
    assert len(parts) == 3
    assert all(p.outcome == "retried" for p in parts)
