"""Web pages for looking back at agent runs, one turn at a time.

Everything is rebuilt from what a run saves, so it also works on runs made before this
existed. The pages are plain files: open them in a browser, no server needed.
"""

import base64
import io
import json
import re
from importlib.resources import files
from pathlib import Path
from typing import Any

from PIL import Image, ImageSequence
from pydantic_ai import BinaryContent
from pydantic_ai.messages import (
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)

FRAME_MS = 400  # how long the GIF shows each turn
PAGE = "viewer.html"
HEADING = re.compile(r"^(.+), x=(\d+) y=(\d+)")  # first line of a text map


def data_url(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode()


def screens(gif: Path) -> list[str]:
    """The screen at the start and after each turn. The GIF format merges screens that
    did not change into one longer frame, so split those again by duration."""
    found = []
    with Image.open(gif) as image:
        for frame in ImageSequence.Iterator(image):
            buffer = io.BytesIO()
            frame.convert("L").save(buffer, format="PNG")
            turns = round(frame.info["duration"] / FRAME_MS)
            found += [data_url(buffer.getvalue())] * turns
    return found


def shown(request: ModelRequest) -> list[dict[str, str]]:
    """What a request put in front of the model, as labelled text and images."""
    items = []
    for part in request.parts:
        if isinstance(part, UserPromptPart):
            label, content = "prompt", part.content
        elif isinstance(part, ToolReturnPart):
            label, content = part.tool_name, part.content
        elif isinstance(part, RetryPromptPart):
            label, content = part.tool_name or "retry", part.model_response()
        else:
            continue
        if rejected(part):
            label += " (rejected)"
        for item in content if isinstance(content, list | tuple) else [content]:
            if isinstance(item, BinaryContent):
                items.append({"label": label, "image": data_url(item.data)})
            else:
                text = item if isinstance(item, str) else json.dumps(item, default=str)
                items.append({"label": label, "text": text})
    return items


def rejected(part: object) -> bool:
    return isinstance(part, RetryPromptPart) or (
        isinstance(part, ToolReturnPart) and part.outcome != "success"
    )


def whereabouts(items: list[dict[str, str]]) -> tuple[str, int, int] | None:
    """Map, x and y from the newest text map, such as "Pallet Town, x=5 y=6, facing up"."""
    for item in reversed(items):
        if found := HEADING.match(item.get("text", "")):
            return found[1], int(found[2]), int(found[3])
    return None


def outcome(
    turn: dict[str, Any], after: ModelRequest, start: tuple | None, same_screen: bool
) -> dict[str, str]:
    """What a turn led to, in a few words."""
    results = shown(after)
    if any(rejected(part) for part in after.parts):
        return {"kind": "rejected", "text": "The action was rejected as invalid"}
    heard = [i["text"] for i in results if i.get("text", "").startswith("Dialogue:")]
    if heard:
        return {"kind": "text", "text": "Read: " + " ".join(heard[-1].split("\n")[1:])}
    speech = [i["text"] for i in results if i.get("text", "").startswith("Text on ")]
    if speech:
        words = " ".join(speech[-1].split("\n")[1:])
        return {"kind": "text", "text": f"Text on screen: {words}"}
    if not turn["actions"]:
        return {"kind": "other", "text": "Did not act, and was asked to go on"}
    if all(action["tool"] == "screenshot" for action in turn["actions"]):
        return {"kind": "look", "text": "Got a screenshot"}
    end = whereabouts(results)
    if start and end:
        if end[0] != start[0]:
            return {"kind": "place", "text": f"Entered {end[0]}"}
        if any(i.get("text", "").startswith("Text on ") for i in turn["shown"]):
            # The position from before the text is out of date.
            return {"kind": "other", "text": "The text closed"}
        across, down = end[1] - start[1], end[2] - start[2]
        moves = [
            f"{abs(squares)} {names[squares > 0]}"
            for squares, names in ((across, ("left", "right")), (down, ("up", "down")))
            if squares
        ]
        if moves:
            return {"kind": "move", "text": "Moved " + ", ".join(moves)}
    if same_screen:
        return {"kind": "nothing", "text": "Nothing changed"}
    return {"kind": "other", "text": "Stayed in place" if start and end else ""}


def price(response: ModelResponse) -> float | None:
    try:
        return float(response.cost().total_price)
    except (LookupError, AssertionError):
        return None  # a Claude plan, or a model without a known price


def load(folder: Path) -> dict[str, Any]:
    """One run, as the data its page needs."""
    messages = ModelMessagesTypeAdapter.validate_json(
        (folder / "messages.json").read_bytes()
    )
    saved = folder / "run.json"
    details = json.loads(saved.read_text()) if saved.exists() else {}
    maps = details.get("maps", [])

    pictures = screens(folder / "replay.gif")

    turns: list[dict[str, Any]] = []
    here = None
    for index, message in enumerate(messages):
        if not isinstance(message, ModelResponse):
            continue
        before = messages[index - 1] if index else None
        after = messages[index + 1] if index + 1 < len(messages) else None
        number = len(turns)
        items = shown(before) if isinstance(before, ModelRequest) else []
        here = whereabouts(items) or here
        turn = {
            "thought": "\n".join(
                p.content for p in message.parts if isinstance(p, TextPart)
            ),
            "actions": [
                {"tool": p.tool_name, "args": p.args_as_dict()}
                for p in message.parts
                if isinstance(p, ToolCallPart)
            ],
            "shown": items,
            "place": maps[number] if number < len(maps) else here and here[0],
            "tokens_in": message.usage.input_tokens,
            "tokens_out": message.usage.output_tokens,
            "cost": price(message),
        }
        if isinstance(after, ModelRequest):
            same = pictures[number : number + 1] == pictures[number + 1 : number + 2]
            turn["outcome"] = outcome(turn, after, here, same)
        else:
            turn["outcome"] = {"kind": "end", "text": "Stopped playing"}
        turns.append(turn)

    last = messages[-1] if messages else None
    end = whereabouts(shown(last)) if isinstance(last, ModelRequest) else None
    final = maps[-1] if maps else (end or here or [None])[0]
    first = next((m for m in messages if isinstance(m, ModelResponse)), None)
    texts = [i["text"] for i in turns[0]["shown"] if "text" in i] if turns else []
    actions = [action for turn in turns for action in turn["actions"]]
    costs = [turn["cost"] for turn in turns]
    return {
        "name": folder.name,
        "goal": details.get("goal") or (texts[0] if texts else ""),
        "model": f"{first.provider_name}:{first.model_name}" if first else "unknown",
        "view": details.get("view") or ("text" if len(texts) > 1 else "screen"),
        # Runs from before run.json: the last map the model was shown settles it.
        "reached": details.get("reached", final == "Oak's lab"),
        "reason": details.get("reason", ""),
        "explore": details.get("explore", False),
        "journal": details.get("journal"),  # None: a screen run, or an older one
        "presses": sum(
            len(a["args"].get("buttons", []))
            for a in actions
            if a["tool"] == "press_buttons"
        ),
        "screenshots": sum(a["tool"] == "screenshot" for a in actions),
        "tokens_in": sum(turn["tokens_in"] for turn in turns),
        "tokens_out": sum(turn["tokens_out"] for turn in turns),
        "cost": None if None in costs else sum(costs),
        "turns": turns,
        "final_place": final,
        "screens": pictures,
    }


def render(template: str, data: object) -> str:
    # "<" is escaped so that nothing a model wrote can end the script element.
    payload = json.dumps(data, default=str).replace("<", "\\u003c")
    page = files("dunsparce").joinpath("web", template).read_text(encoding="utf-8")
    return page.replace("/*DATA*/null", payload)


def write_page(folder: Path) -> dict[str, Any]:
    """Write a run's page and return the run without its bulky parts."""
    run = load(folder)
    (folder / PAGE).write_text(render("run.html", run), encoding="utf-8")
    summary = {k: v for k, v in run.items() if k not in ("turns", "screens", "journal")}
    return summary | {"turns": len(run["turns"]), "page": f"{folder.name}/{PAGE}"}


def write_index(runs: Path) -> Path:
    """Write a page for every run in `runs`, newest first, and an index of them."""
    folders = sorted((f.parent for f in runs.glob("*/messages.json")), reverse=True)
    index = runs / "index.html"
    summaries = [write_page(folder) for folder in folders]
    index.write_text(render("index.html", summaries), encoding="utf-8")
    return index
