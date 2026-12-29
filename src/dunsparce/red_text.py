"""Reading Pokémon Red's text boxes without catching them half-printed."""

from dunsparce import red_memory
from dunsparce.emulator import Emulator
from dunsparce.red_view import BOX_CORNER, CHARACTERS, screen_text

ARROW = 0xEE  # blinks when the game is waiting for a button
CURSOR = 0xED  # points at an item in a menu or a yes/no question
BLANK = 0x7F
POLL = 4  # frames between looks at the screen
STEADY = 24  # frames without a change before the text counts as printed
TEXT_ROWS = (14, 16)  # the two lines of the box at the bottom of the screen
MAX_BOXES = 80


def tiles_without_arrow(emulator: Emulator) -> list[list[int]]:
    rows = red_memory.screen_tiles(emulator.pyboy)
    return [[BLANK if tile == ARROW else tile for tile in row] for row in rows]


def on_screen(emulator: Emulator, tile: int) -> bool:
    return any(tile in row for row in red_memory.screen_tiles(emulator.pyboy))


def dialogue_open(emulator: Emulator) -> bool:
    """Whether the box at the bottom of the screen is there. Menus alone do not count."""
    return red_memory.screen_tiles(emulator.pyboy)[12][0] == BOX_CORNER


def settle(emulator: Emulator, limit: int = 600) -> bool:
    """If a text box or menu is open, wait until it has finished printing.
    Returns whether a dialogue is open."""
    steady, before = 0, tiles_without_arrow(emulator)
    for _ in range(0, limit, POLL):
        if steady >= STEADY or not on_screen(emulator, BOX_CORNER):
            break
        emulator.wait(POLL)
        now = tiles_without_arrow(emulator)
        steady = steady + POLL if now == before else 0
        before = now
    return dialogue_open(emulator)


def wait_for_turn(emulator: Emulator, limit: int = 120) -> None:
    """Wait until the game asks for a button, or moves on by itself. Some text has no
    arrow, so after `limit` frames without a change, assume it wants a button too."""
    before = tiles_without_arrow(emulator)
    for _ in range(0, limit, POLL):
        if on_screen(emulator, ARROW) or tiles_without_arrow(emulator) != before:
            return
        emulator.wait(POLL)


def box_lines(emulator: Emulator) -> list[str]:
    """The two lines of dialogue, or nothing if a menu covers them."""
    rows = red_memory.screen_tiles(emulator.pyboy)
    if not dialogue_open(emulator) or any(CURSOR in row for row in rows[13:17]):
        return []
    lines = (
        "".join(CHARACTERS.get(tile, " ") for tile in rows[row][1:19] if tile != ARROW)
        for row in TEXT_ROWS
    )
    return [stripped for line in lines if (stripped := line.strip())]


def read_dialogue(emulator: Emulator) -> str:
    """Page through text until it closes or offers a choice. Returns all of it.

    Pages with B: it advances text as A does, but never picks a menu item or starts the
    same conversation again."""
    transcript: list[str] = []
    for _ in range(MAX_BOXES):
        emulator.settle_text()
        if screen_text(emulator.pyboy) is None:
            break
        lines = box_lines(emulator)
        # Text scrolls up a line at a time, so the last line read can come round again.
        if lines and transcript and lines[0] == transcript[-1]:
            lines = lines[1:]
        if lines != transcript[-len(lines) :]:
            transcript += lines
        if on_screen(emulator, CURSOR):
            break
        before = tiles_without_arrow(emulator)
        wait_for_turn(emulator)
        if tiles_without_arrow(emulator) == before:
            emulator.press("b")
    return "\n".join(transcript)
