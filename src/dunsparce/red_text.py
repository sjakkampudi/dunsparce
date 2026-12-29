"""Reading Pokémon Red's text boxes without catching them half-printed."""

from dunsparce import red_memory
from dunsparce.emulator import Emulator
from dunsparce.red_view import BOX_CORNER, CHARACTERS, screen_text

ARROW = 0xEE  # blinks when the game is waiting for a button
CURSOR = 0xED  # points at an item in a menu or a yes/no question
BLANK = 0x7F
POLL = 4  # frames between looks at the screen
STEADY = 24  # frames without a change before the text counts as printed
BOX_TOP = 12  # first row of the box at the bottom of the screen
TEXT_ROWS = (14, 16)  # the two lines inside it
MENU_CORNER = (0, 10)  # row and column of the Start menu's corner
STUCK = 120  # frames with nothing to read and no control before trying a button
MAX_ROUNDS = 400


def tiles_without_arrow(emulator: Emulator) -> list[list[int]]:
    rows = red_memory.screen_tiles(emulator.pyboy)
    return [[BLANK if tile == ARROW else tile for tile in row] for row in rows]


def on_screen(emulator: Emulator, tile: int) -> bool:
    return any(tile in row for row in red_memory.screen_tiles(emulator.pyboy))


def dialogue_open(emulator: Emulator) -> bool:
    """Whether the box at the bottom of the screen is there. Menus alone do not count."""
    return red_memory.screen_tiles(emulator.pyboy)[BOX_TOP][0] == BOX_CORNER


def printed(emulator: Emulator) -> list[list[int]]:
    """What to watch while text prints. Battles animate above a dialogue, so only the box
    counts when there is one."""
    tiles = tiles_without_arrow(emulator)
    return tiles[BOX_TOP:] if dialogue_open(emulator) else tiles


def settle(emulator: Emulator, limit: int = 600) -> bool:
    """If a text box or menu is open, wait until it has finished printing.
    Returns whether a dialogue is open."""
    steady, before = 0, printed(emulator)
    for _ in range(0, limit, POLL):
        if steady >= STEADY or not on_screen(emulator, BOX_CORNER):
            break
        emulator.wait(POLL)
        now = printed(emulator)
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
    if not dialogue_open(emulator) or any(CURSOR in row for row in rows[BOX_TOP:]):
        return []
    lines = (
        "".join(CHARACTERS.get(tile, " ") for tile in rows[row][1:19] if tile != ARROW)
        for row in TEXT_ROWS
    )
    return [stripped for line in lines if (stripped := line.strip())]


def in_control(emulator: Emulator) -> bool:
    """Whether the player can act: would Start open the menu? Tries it, then undoes it."""
    state = emulator.snapshot()
    emulator.press("start", frames=40)
    row, column = MENU_CORNER
    opened = red_memory.screen_tiles(emulator.pyboy)[row][column] == BOX_CORNER
    emulator.restore(state)
    return opened


def play_out(emulator: Emulator) -> str:
    """Page through text and wait out scripted scenes, until there is something to decide:
    a choice, a menu, or control of the player. Returns everything that was said.

    Pages with B: it advances text as A does, but never picks a menu item or starts the
    same conversation again."""
    transcript: list[str] = []
    asked, emulator.question = emulator.question, None
    idle = 0
    for _ in range(MAX_ROUNDS):
        emulator.settle_text()
        if not dialogue_open(emulator):
            # A box without a dialogue is a menu or a page the player opened.
            if screen_text(emulator.pyboy) is not None or in_control(emulator):
                break
            emulator.wait(STEADY)
            idle += STEADY
            if idle >= STUCK:  # some pages, like a Pokédex entry, have no box
                emulator.press("b")
                idle = 0
            continue
        idle = 0
        lines = box_lines(emulator)
        # Text scrolls up a line at a time, so the last line read can come round again.
        if lines and transcript and lines[0] == transcript[-1]:
            lines = lines[1:]
        if lines != transcript[-len(lines) :]:
            transcript += lines
        if on_screen(emulator, CURSOR):
            emulator.question = box_lines(emulator)
            if transcript == asked:
                return ""  # the same question as before, with the cursor moved
            break
        before = tiles_without_arrow(emulator)
        wait_for_turn(emulator)
        if tiles_without_arrow(emulator) == before:
            emulator.press("b")
    return "\n".join(transcript)
