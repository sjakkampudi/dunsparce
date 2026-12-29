"""Check what we read from memory against what the game shows.

Plays from power-on to the first rival battle using only buttons. At each step it compares
memory with something that does not depend on it: which way the pixels scrolled, the
sprites the hardware drew, or numbers printed on a screen. It also draws every claim on
top of the real screenshots, for the parts only an eye can judge.
"""

import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from dunsparce import red_memory
from dunsparce.emulator import Button, Emulator
from dunsparce.pokemon_red import read_state
from dunsparce.red_view import CHARACTERS, describe_map, map_grid, screen_text
from dunsparce.starter import (
    OAKS_LAB,
    decline_nickname,
    dismiss_text_then_step,
    go_to_nickname_prompt,
    new_game,
    press_until,
    walk,
)

SQUARE = 16
SCALE = 3
STEPS: dict[Button, tuple[int, int]] = {
    "up": (0, -1),
    "down": (0, 1),
    "left": (-1, 0),
    "right": (1, 0),
}
COLORS = {
    "#": "red",
    "D": "blue",
    "N": "orange",
    "P": "magenta",
    "O": "cyan",
    "S": "gold",
    "@": "lime",
}
# From the same place to a square beside each sign, the way to face, and what it says.
PALLET_SIGNS: list[tuple[list[tuple[Button, int]], Button, str]] = [
    ([("left", 2)], "up", "RED's house"),
    ([("right", 6)], "up", "BLUE's house"),
    ([("right", 2), ("down", 2)], "down", "PALLET TOWN"),
    ([("right", 11), ("down", 6), ("left", 3)], "down", "OAK POKéMON"),
]
CHARMANDER_BASE = {"ATTACK": 52, "DEFENSE": 43, "SPEED": 65, "SPECIAL": 50}
CHARMANDER_BASE_HP = 39
# From Red's front door to the square below each door in Pallet Town.
PALLET_DOORS: list[list[tuple[Button, int]]] = [
    [],
    [("right", 8)],
    [("right", 11), ("down", 6), ("left", 4)],
]

Pixels = np.ndarray


@dataclass
class Check:
    """One claim about memory, tested many times during the playthrough."""

    name: str
    covers: str
    minimum: int
    passed: int = 0
    failures: list[str] = field(default_factory=list)

    def record(self, ok: bool, detail: str) -> None:
        if ok:
            self.passed += 1
        else:
            self.failures.append(detail)

    @property
    def ok(self) -> bool:
        return not self.failures and self.passed >= self.minimum


def pixels(emulator: Emulator) -> Pixels:
    image = Image.open(io.BytesIO(emulator.screenshot())).convert("L")
    return np.asarray(image).astype(int)


def scroll(before: Pixels, after: Pixels) -> tuple[int, int] | None:
    """How many squares the view moved, from pixels alone. None if it is a new scene."""
    scores = {}
    height, width = before.shape
    for dx, dy in [(0, 0), *STEPS.values()]:
        x, y = dx * SQUARE, dy * SQUARE
        old = before[max(y, 0) : height + min(y, 0), max(x, 0) : width + min(x, 0)]
        new = after[max(-y, 0) : height + min(-y, 0), max(-x, 0) : width + min(-x, 0)]
        scores[dx, dy] = (old == new).mean()
    best = max(scores, key=scores.__getitem__)
    return best if scores[best] > 0.9 else None


def drawn_sprites(emulator: Emulator) -> set[tuple[int, int]] | None:
    """Squares where the hardware is drawing sprites. None while something is moving."""
    squares = set()
    for index in range(40):
        sprite = emulator.pyboy.get_sprite(index)
        if sprite.on_screen:
            if sprite.x % 8 or (sprite.y + 4) % 8:
                return None
            squares.add((sprite.x // SQUARE, (sprite.y + 4) // SQUARE))
    return squares


def player_picture(emulator: Emulator) -> frozenset:
    """The four hardware sprites that make up the player."""
    parts = (emulator.pyboy.get_sprite(index) for index in range(4))
    return frozenset((s.x, s.y, s.tile_identifier, s.attr_x_flip) for s in parts)


class Playthrough:
    emulator: Emulator

    def __init__(self, folder: Path):
        self.folder = folder
        self.frames: list[Image.Image] = []
        self.pictures: dict[frozenset, str] = {}
        self.glyphs: dict[int, bytes] = {}
        self.scenes = 0
        self.checks: dict[str, Check] = {}
        for name, covers, minimum in (
            ("route", "the scripted buttons reach every scene", 1),
            ("scroll", "PLAYER_X and PLAYER_Y change as the screen scrolls", 20),
            ("walls", "walkable (PyBoy wrapper) and SPRITES_* block as marked", 60),
            (
                "doors",
                "WARP_COUNT, WARPS and CURRENT_MAP: every D, and only a D, leads out",
                6,
            ),
            ("signs", "SIGN_COUNT and SIGNS: every S, and only an S, can be read", 5),
            ("sprites", "SPRITES_1 and SPRITES_2 match the drawn sprites", 20),
            ("facing", "PLAYER_FACING follows the button and the drawing", 60),
            ("text", "TILE_MAP matches the letters drawn on screen", 200),
            ("party", "PARTY_COUNT and PARTY_MON_1_LEVEL match the party menu", 2),
            ("stats", "party (PyBoy wrapper), with DVs, gives the shown stats", 6),
            (
                "battle",
                "IS_IN_BATTLE says trainer at the FIGHT menu, and not before",
                2,
            ),
        ):
            self.checks[name] = Check(name, covers, minimum)

    def probe(self) -> None:
        """Try all four directions from here, undoing each, and compare with memory."""
        emulator, pyboy = self.emulator, self.emulator.pyboy
        if screen_text(pyboy):
            return
        self.check_sprites()
        start = emulator.snapshot()
        here = red_memory.position(pyboy)
        for direction, (dx, dy) in STEPS.items():
            symbol = map_grid(pyboy)[4 + dy][4 + dx]
            before = pixels(emulator)
            for _ in range(2):  # the first press may only turn the player
                emulator.press(direction, frames=32)
                shift = scroll(before, pixels(emulator))
                if shift != (0, 0):
                    break
            now = red_memory.position(pyboy)
            where = f"{here} {direction}: screen moved {shift}, memory says {now}"
            if shift is not None and not screen_text(pyboy):
                moved = (now.x - here.x, now.y - here.y)
                same_map = now.map_id == here.map_id
                self.checks["scroll"].record(same_map and moved == shift, where)
                self.check_facing(direction, where)
                if symbol != "D":
                    expected = (dx, dy) if symbol == "." else (0, 0)
                    detail = f"{where}, marked {symbol}"
                    self.checks["walls"].record(shift == expected, detail)
            emulator.restore(start)

    def check_facing(self, direction: Button, where: str) -> None:
        claim = red_memory.facing(self.emulator.pyboy)
        known = self.pictures.setdefault(player_picture(self.emulator), claim)
        ok = claim == direction == known
        self.checks["facing"].record(ok, f"{where}, facing {claim}, drawn as {known}")

    def check_sprites(self) -> None:
        drawn = drawn_sprites(self.emulator)
        if drawn is None:
            return
        grid = map_grid(self.emulator.pyboy)
        # Row 0 is skipped: sprites sit 4 pixels high, so its sprites are cut off.
        claimed = {
            (column, row)
            for row in range(1, 9)
            for column in range(10)
            if grid[row][column] in "NPO@"
        }
        drawn = {square for square in drawn if square[1] > 0}
        where = red_memory.position(self.emulator.pyboy)
        detail = f"{where}: drawn {sorted(drawn)}, memory {sorted(claimed)}"
        self.checks["sprites"].record(claimed == drawn, detail)

    def check_text(self) -> None:
        """The same letter in memory must always be the same drawing, and no other's."""
        image = pixels(self.emulator)
        for row, tiles in enumerate(red_memory.screen_tiles(self.emulator.pyboy)):
            for column, tile in enumerate(tiles):
                if tile not in CHARACTERS:
                    continue
                y, x = row * 8, column * 8
                drawing = image[y : y + 8, x : x + 8].tobytes()
                known = self.glyphs.setdefault(tile, drawing)
                owners = [t for t, d in self.glyphs.items() if d == drawing]
                letter = CHARACTERS[tile]
                detail = (
                    f"{letter!r} at column {column}, row {row} is drawn differently"
                )
                self.checks["text"].record(
                    known == drawing and owners == [tile], detail
                )

    def step(self, direction: Button) -> None:
        """Take one real step, checking the square first and any door afterwards."""
        self.probe()
        emulator, pyboy = self.emulator, self.emulator.pyboy
        dx, dy = STEPS[direction]
        here, before = red_memory.position(pyboy), pixels(emulator)
        symbol = map_grid(pyboy)[4 + dy][4 + dx]
        on_door = (here.x, here.y) in red_memory.warps(pyboy)
        press_until(
            emulator, direction, lambda: scroll(before, pixels(emulator)) != (0, 0), 20
        )
        emulator.wait(16)
        if scroll(before, pixels(emulator)) is None and not screen_text(pyboy):
            emulator.wait(90)
            now = red_memory.position(pyboy)
            ok = (symbol == "D" or on_door) and now.map_id != here.map_id
            detail = f"new scene from {here} going {direction} onto {symbol}, now {now}"
            self.checks["doors"].record(ok, detail)
        self.frames.append(annotate(emulator))

    def check_every_door(self, paths: list[list[tuple[Button, int]]]) -> None:
        """Go through each door on this map. The ones that lead somewhere, by the pixels,
        must be exactly the ones memory lists."""
        emulator, pyboy = self.emulator, self.emulator.pyboy
        start, proven = emulator.snapshot(), set()
        listed = red_memory.warps(pyboy)
        for path in paths:
            walk(emulator, *path)
            here = red_memory.position(pyboy)
            before = pixels(emulator)
            for _ in range(2):  # the first press may only turn the player
                if scroll(before, pixels(emulator)) == (0, 0):
                    emulator.press("up")
            emulator.wait(90)
            if scroll(before, pixels(emulator)) is None:
                proven.add((here.x, here.y - 1))
            self.scene("through_a_door", "the inside of a building")
            now = red_memory.position(pyboy)
            self.checks["doors"].record(
                now.map_id != here.map_id, f"up from {here} led to {now}"
            )
            emulator.restore(start)
        detail = f"doors that work {sorted(proven)}, memory {sorted(listed)}"
        self.checks["doors"].record(sorted(proven) == sorted(listed), detail)

    def check_every_sign(self) -> None:
        """Read each sign on this map. The ones with text on screen must be exactly the
        ones memory lists."""
        emulator, pyboy = self.emulator, self.emulator.pyboy
        start, proven = emulator.snapshot(), set()
        listed = red_memory.signs(pyboy)
        for path, direction, expected in PALLET_SIGNS:
            walk(emulator, *path)
            here = red_memory.position(pyboy)
            before = pixels(emulator)
            emulator.press(direction)
            emulator.press("a", frames=90)
            text = screen_text(pyboy) or ""
            changed = scroll(before, pixels(emulator)) != (0, 0) or bool(text)
            if changed and expected in text:
                dx, dy = STEPS[direction]
                proven.add((here.x + dx, here.y + dy))
            detail = f"from {here} facing {direction}: {text!r}, expected {expected}"
            self.checks["signs"].record(expected in text, detail)
            self.scene("a_sign", f"a sign that starts with {expected}")
            emulator.restore(start)
        detail = f"signs that can be read {sorted(proven)}, memory {sorted(listed)}"
        self.checks["signs"].record(sorted(proven) == sorted(listed), detail)

    def scene(self, name: str, look_for: str) -> None:
        """Save an annotated screenshot for a person or agent to judge."""
        if screen_text(self.emulator.pyboy):
            self.check_text()
        self.scenes += 1
        image = annotate(self.emulator, f"CHECK BY EYE: {look_for}")
        image.save(self.folder / f"{self.scenes:02}_{name}.png")
        self.frames.append(image)


def annotate(emulator: Emulator, note: str = "") -> Image.Image:
    """The real screen, the same screen with memory's claims drawn on it, and the claims."""
    pyboy = emulator.pyboy
    screen = Image.open(io.BytesIO(emulator.screenshot())).convert("RGB")
    width, height = screen.width * SCALE, screen.height * SCALE
    screen = screen.resize((width, height), Image.Resampling.NEAREST)
    canvas = Image.new("RGB", (width * 2 + 370, height + 60), "white")
    canvas.paste(screen, (0, 0))
    canvas.paste(screen, (width + 10, 0))
    draw = ImageDraw.Draw(canvas)
    text = screen_text(pyboy)
    if text is None:
        size = SQUARE * SCALE
        for row, symbols in enumerate(map_grid(pyboy)):
            for column, symbol in enumerate(symbols):
                if symbol in COLORS:
                    x, y = width + 10 + column * size, row * size
                    box = (x + 2, y + 2, x + size - 3, y + size - 3)
                    draw.rectangle(box, outline=COLORS[symbol], width=3)
        text = (
            describe_map(pyboy)
            + "\n\nred blocked, blue door\norange person, magenta Pokemon\ncyan object, gold sign, lime you"
        )
    state = read_state(pyboy)
    party = [f"#{m.species_id} L{m.level} {m.hp}/{m.max_hp}HP" for m in state.party]
    claims = f"MEMORY SAYS\nmap {state.map_id}  battle {red_memory.battle(pyboy)}\n"
    claims += f"party {red_memory.party_count(pyboy)} {party}\n\n{text}"
    claims = claims.replace("é", "e")  # not in Pillow's built-in font
    draw.multiline_text(
        (width * 2 + 20, 5), claims, "black", ImageFont.load_default(15), spacing=3
    )
    draw.text(
        (8, height + 18), note.replace("é", "e"), "black", ImageFont.load_default(18)
    )
    return canvas


def check_stats(play: Playthrough) -> None:
    """Open the party and stats screens and compare the printed numbers with memory."""
    emulator, pyboy = play.emulator, play.emulator.pyboy
    state = emulator.snapshot()
    emulator.press("start", frames=60)
    play.scene("start_menu", "the text matches the menu")
    emulator.press("a", frames=90)
    play.scene("party_menu", "one entry, level 5, same HP")
    menu = screen_text(pyboy) or ""
    mon = read_state(pyboy).party[0]
    party = play.checks["party"]
    shown = re.findall(r"^[A-Z]+ +(\d+)$", menu, re.MULTILINE)
    party.record(len(shown) == red_memory.party_count(pyboy), f"menu lists {shown}")
    level = red_memory.first_level(pyboy)
    party.record(shown[:1] == [str(level)], f"menu shows level {shown}, memory {level}")

    emulator.press("a", frames=60)
    emulator.press("a", frames=200)
    play.scene("stats_screen", "CHARMANDER, level 5, stats as in the text")
    screen = (screen_text(pyboy) or "").replace("TYPE1/", "")
    stats = play.checks["stats"]
    hp = re.search(r"(\d+)/ *(\d+)", screen)
    shown_hp = tuple(map(int, hp.groups())) if hp else None
    stats.record(shown_hp == (mon.hp, mon.max_hp), f"HP {shown_hp}, memory {mon}")

    dvs = [mon.dvs >> shift & 15 for shift in (12, 8, 4, 0)]
    for (name, base), dv in zip(CHARMANDER_BASE.items(), dvs, strict=True):
        number = re.search(rf"{name}\D*(\d+)", screen)
        expected = (base + dv) * 2 * mon.level // 100 + 5
        shown_stat = int(number[1]) if number else None
        detail = f"{name}: screen {shown_stat}, from DVs {mon.dvs:04X} {expected}"
        stats.record(shown_stat == expected, detail)
    # The HP DV is made of the lowest bit of each of the others.
    hp_dv = sum((dv & 1) << shift for dv, shift in zip(dvs, (3, 2, 1, 0), strict=True))
    expected = (CHARMANDER_BASE_HP + hp_dv) * 2 * mon.level // 100 + mon.level + 10
    stats.record(
        shown_hp == (expected, expected), f"HP {shown_hp}, from DVs {expected}"
    )
    emulator.restore(state)


def playthrough(play: Playthrough, rom: Path) -> None:
    """The scripted route, from power-on to the first rival battle."""
    with Emulator(rom) as emulator:
        play.emulator = emulator
        pyboy = emulator.pyboy

        new_game(emulator)
        play.checks["party"].record(
            red_memory.party_count(pyboy) == 0, "party at start"
        )
        play.scene("bedroom", "Red's bedroom; boxes sit on walls, bed, TV and plant")
        for direction, count in (("up", 5), ("right", 3)):
            for _ in range(count):
                play.step(direction)
        play.scene("downstairs", "ground floor, on the stairs; Mom has the orange box")
        for direction, count in (("down", 5), ("left", 4), ("down", 2)):
            for _ in range(count):
                play.step(direction)
        play.scene("pallet_town", "outdoors at Red's front door; the door is blue")
        play.check_every_door(PALLET_DOORS)
        play.check_every_sign()
        for _ in range(5):
            play.step("right")
        play.scene("blues_house", "house boxed red, its sign gold, its door blue")
        for _ in range(5):
            play.step("up")
        press_until(emulator, "b", lambda: "OAK" in (screen_text(pyboy) or ""), 20)
        emulator.wait(60)
        play.scene("oak_speaks", "the text matches Oak's words")
        press_until(
            emulator, "b", lambda: red_memory.position(pyboy) == (OAKS_LAB, 5, 3)
        )
        dismiss_text_then_step(emulator, "down")
        play.probe()
        play.scene("lab", "Oak's lab; orange on people, cyan on balls and books")

    with Emulator(rom) as emulator:
        play.emulator, pyboy = emulator, emulator.pyboy
        go_to_nickname_prompt(emulator, "charmander")
        play.scene("nickname", "the text matches the nickname question")
        decline_nickname(emulator)
        dismiss_text_then_step(emulator, "down")
        check_stats(play)
        kind = red_memory.battle(pyboy)
        play.checks["battle"].record(kind == "none", f"before the battle: {kind}")
        walk(emulator, ("left", 1))
        press_until(emulator, "down", lambda: screen_text(pyboy) is not None, 6)
        press_until(emulator, "b", lambda: "FIGHT" in (screen_text(pyboy) or ""))
        play.scene("battle", "a battle, and memory says battle trainer")
        kind = red_memory.battle(pyboy)
        play.checks["battle"].record(kind == "trainer", f"at the FIGHT menu: {kind}")
        play.checks["route"].record(True, "")


def collect(rom: Path, folder: Path) -> list[Check]:
    """Play through and write annotated screenshots, a GIF and a report to `folder`."""
    folder.mkdir(parents=True)
    play = Playthrough(folder)
    try:
        playthrough(play, rom)
    except TimeoutError as error:
        # A wrong address usually ends here: the route waits for something memory never says.
        play.checks["route"].record(False, f"stuck: {error}")
    if play.frames:
        play.frames[0].save(
            folder / "playthrough.gif",
            save_all=True,
            append_images=play.frames[1:],
            duration=500,
        )
    checks = list(play.checks.values())
    (folder / "report.md").write_text(report(checks))
    return checks


def report(checks: list[Check]) -> str:
    lines = ["# Memory evidence", ""]
    for check in checks:
        verdict = "PASS" if check.ok else "FAIL"
        count = f"{check.passed} passed (needs {check.minimum})"
        count += f", {len(check.failures)} failed"
        lines.append(f"- {verdict} {check.name}: {check.covers}. {count}")
        lines += [f"  - {failure}" for failure in check.failures[:5]]
    return "\n".join(lines) + "\n"
