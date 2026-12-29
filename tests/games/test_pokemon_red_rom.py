"""Real-ROM tests. Skipped unless run with `-m rom` and the supported ROM is present."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from dunsparce.cli import main
from dunsparce.core.states import build_state, sidecar_path
from dunsparce.emulators.pyboy import PyBoyEmulator
from dunsparce.games.pokemon_red import memory
from dunsparce.games.pokemon_red.game import SUPPORTED_SHA1, PokemonRed
from dunsparce.games.pokemon_red.states import RECIPES

pytestmark = pytest.mark.rom
ROOT = Path(__file__).resolve().parents[2]


def emulator_at(rom: Path, state: Path) -> PyBoyEmulator:
    emu = PyBoyEmulator()
    emu.load(rom.read_bytes())
    emu.load_state(state.read_bytes())
    return emu


def press(emu: PyBoyEmulator, *buttons: str) -> None:
    for button in buttons:
        emu.run(8, (button,))
        emu.run(16)


def test_identify(red_rom_path: Path) -> None:
    info = PokemonRed().identify(red_rom_path.read_bytes())
    assert info.sha1 == SUPPORTED_SHA1
    assert info.title == "POKEMON RED"


def test_bedroom_state_is_reproducible(
    red_rom_path: Path, bedroom_state: Path, tmp_path: Path
) -> None:
    emu = PyBoyEmulator()
    path, digest = build_state(
        RECIPES["bedroom"], emu, red_rom_path.read_bytes(), SUPPORTED_SHA1, "pokemon_red", tmp_path
    )
    emu.close()
    assert path.read_bytes() == bedroom_state.read_bytes()
    sidecar = json.loads(sidecar_path(path).read_text())
    assert sidecar["sha256"] == digest
    assert sidecar["rom_sha1"] == SUPPORTED_SHA1
    assert sidecar["emulator"] == {"name": "pyboy", "version": emu.version}


# Memory reads, each checked at two or more points whose values were confirmed by eye on the
# screen (bedroom: player in the middle of the room below the console; ground floor: on the
# stairs at the top right; outside: on the path one tile below Red's front door).


def test_memory_in_the_bedroom(red_rom_path: Path, bedroom_state: Path) -> None:
    emu = emulator_at(red_rom_path, bedroom_state)
    assert memory.position(emu) == (memory.REDS_HOUSE_2F, 3, 6)
    press(emu, "RIGHT", "UP")
    assert memory.position(emu) == (memory.REDS_HOUSE_2F, 4, 5)  # x and y each moved once
    emu.close()


def test_memory_downstairs_and_outside(red_rom_path: Path, bedroom_state: Path) -> None:
    emu = emulator_at(red_rom_path, bedroom_state)
    press(emu, "RIGHT", *["UP"] * 5, *["RIGHT"] * 3)
    assert memory.position(emu) == (memory.REDS_HOUSE_1F, 7, 1)
    emu.run(60)
    press(emu, *["DOWN"] * 5, *["LEFT"] * 4, "DOWN", "DOWN")
    emu.run(120)
    assert memory.position(emu) == (memory.PALLET_TOWN, 5, 6)
    emu.close()


def test_screen_text_reads_the_title_menu(red_rom_path: Path) -> None:
    emu = PyBoyEmulator()
    emu.load(red_rom_path.read_bytes())
    for _ in range(120):
        if any("NEW GAME" in row for row in memory.screen_text(emu)):
            break
        press(emu, "START")
    rows = memory.screen_text(emu)
    assert any("NEW GAME" in r for r in rows) and any("OPTION" in r for r in rows)
    emu.close()


# End to end through the CLI, in a scratch working directory.


@pytest.fixture
def workdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, red_rom_path: Path, bedroom_state: Path
) -> Path:
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    (tmp_path / "states" / "pokemon_red").mkdir(parents=True)
    for suffix in (".state", ".json"):
        shutil.copy(bedroom_state.with_suffix(suffix), tmp_path / "states" / "pokemon_red")
    monkeypatch.setenv("DUNSPARCE_ROM", str(red_rom_path))
    monkeypatch.chdir(tmp_path)
    return tmp_path


def last_manifest(workdir: Path) -> dict:
    run = max((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)
    return json.loads((run / "run.json").read_text())


def test_scripted_exit_house_succeeds(workdir: Path) -> None:
    # rom.path in the experiment is relative to the repo; DUNSPARCE_ROM applies only when
    # rom.path is unset, so clear it.
    assert main(["run", "experiments/red_exit_house_scripted.toml", "--set", 'rom.path=""']) == 0
    data = last_manifest(workdir)
    assert data["stop_reason"] == "success"
    assert [m["name"] for m in data["milestones"]] == ["downstairs", "pallet_town"]
    assert data["start"]["type"] == "state_file"


def test_random_exit_house_hits_step_limit(workdir: Path) -> None:
    code = main(
        [
            "run",
            "experiments/red_exit_house_random.toml",
            "--set",
            'rom.path=""',
            "--set",
            "limits.steps=30",
        ]
    )
    assert code == 0
    assert last_manifest(workdir)["stop_reason"] == "step_limit"


def test_window_gives_the_same_final_state(workdir: Path) -> None:
    hashes = []
    for extra in (
        [],
        ["--window", "--set", 'emulator.window_backend="null"', "--set", "emulator.speed=0"],
    ):
        assert (
            main(
                ["run", "experiments/red_exit_house_scripted.toml", "--set", 'rom.path=""', *extra]
            )
            == 0
        )
        data = last_manifest(workdir)
        hashes.append(data["final_state_hash"])
        assert data["display"]["window"] is bool(extra)
    assert hashes[0] == hashes[1]


def test_replay_verifies_the_scripted_run_and_writes_video(workdir: Path) -> None:
    assert main(["run", "experiments/red_exit_house_scripted.toml", "--set", 'rom.path=""']) == 0
    run = max((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)
    assert main(["replay", str(run), "--video", str(workdir / "walk.gif")]) == 0
    assert (workdir / "walk.gif").stat().st_size > 0


def test_replay_saves_a_state_mid_walk(workdir: Path) -> None:
    assert main(["run", "experiments/red_exit_house_scripted.toml", "--set", 'rom.path=""']) == 0
    run = max((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)
    out = workdir / "states" / "pokemon_red" / "downstairs.state"
    assert main(["replay", str(run), "--to-step", "3", "--save-state", str(out)]) == 0
    emu = PyBoyEmulator()
    emu.load(Path(__import__("os").environ["DUNSPARCE_ROM"]).read_bytes())
    emu.load_state(out.read_bytes())
    assert memory.position(emu) == (memory.REDS_HOUSE_1F, 7, 1)
    emu.close()


def test_llm_stub_walks_out_with_a_resource_notes_and_a_rejection(workdir: Path) -> None:
    assert main(["run", "experiments/red_exit_house_llm_stub.toml", "--set", 'rom.path=""']) == 0
    run = max((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)
    data = json.loads((run / "run.json").read_text())
    assert data["stop_reason"] == "success"
    assert data["agent"]["model"] == "stub"
    assert {r["id"] for r in data["resources"]} == {
        "pokemon_red/controls",
        "gen1/overworld",
        "gen1/type-chart",
    }
    steps = [json.loads(x) for x in (run / "events.jsonl").read_text().splitlines()]
    steps = [e for e in steps if e["type"] == "step"]
    assert steps[0]["info"]["resources_read"] == ["gen1/overworld"]
    assert steps[0]["info"]["notes_updated"] is True
    assert [e["step"] for e in steps if e["action_error"]] == [3]
    exchanges = [
        json.loads(x) for x in (run / "agent" / "exchanges.jsonl").read_text().splitlines()
    ]
    system = exchanges[0]["request"][0]["parts"][0]["content"]
    assert "Leave your house" in system and "# Controls" in system


# -- M7 reads --------------------------------------------------------------------------------


def _press_until(emu: PyBoyEmulator, button: str, done, limit: int) -> None:
    for _ in range(limit):
        if done():
            return
        press(emu, button)
    raise AssertionError(f"gave up pressing {button} at {memory.position(emu)}")


def test_party_count_and_starter_flag_change_when_the_starter_is_chosen(
    red_rom_path: Path, bedroom_state: Path
) -> None:
    """Real play: out of the house, stopped by Oak, into the lab, first Poké Ball."""
    emu = emulator_at(red_rom_path, bedroom_state)
    assert memory.party_count(emu) == 0
    assert not memory.event(emu, memory.EVENT_GOT_STARTER)
    assert memory.badges(emu) == 0

    press(emu, "RIGHT", *["UP"] * 5, *["RIGHT"] * 3)
    emu.run(60)
    press(emu, *["DOWN"] * 5, *["LEFT"] * 4, "DOWN", "DOWN")
    emu.run(120)
    _press_until(emu, "RIGHT", lambda: memory.position(emu)[1] >= 10, 10)
    _press_until(emu, "UP", lambda: memory.position(emu)[2] <= 1, 10)  # Oak: "Hey! Wait!"
    _press_until(emu, "B", lambda: memory.position(emu) == (memory.OAKS_LAB, 5, 3), 400)
    start = memory.position(emu)
    for _ in range(300):  # dismiss Oak's speech until the player can walk
        press(emu, "B", "DOWN")
        if memory.position(emu) != start:
            break
    assert memory.position(emu) == (memory.OAKS_LAB, 5, 4)
    assert memory.party_count(emu) == 0

    press(emu, "RIGHT", "UP")  # face the first Poké Ball on the table
    # A answers YES to "do you want this Pokémon"; stop before the nickname prompt.
    _press_until(emu, "A", lambda: memory.party_count(emu) == 1, 100)
    assert memory.party_count(emu) == 1  # the ball has gone from the table
    # At this moment the game has not yet set the starter flag (it does a few text boxes
    # later), while the flags just before it in the same scene are already set.
    assert not memory.event(emu, memory.EVENT_GOT_STARTER)
    _press_until(emu, "B", lambda: memory.event(emu, memory.EVENT_GOT_STARTER), 60)
    assert memory.party_count(emu) == 1
    # The flag neighbours are untouched: the bit really is flag 0x22.
    assert not memory.event(emu, memory.EVENT_GOT_STARTER + 1)
    assert not memory.event(emu, memory.EVENT_OAK_GOT_PARCEL)
    state = PokemonRed().state(emu)
    assert state["got_starter"] and state["party_count"] == 1 and not state["beat_brock"]
    emu.close()


def _trainer_card(red_rom_path: Path, bedroom_state: Path, badge_byte: int):
    emu = emulator_at(red_rom_path, bedroom_state)
    emu._pyboy.memory[memory.OBTAINED_BADGES] = (
        badge_byte  # test only: set, then let the game show it
    )
    press(emu, "START")
    emu.run(20)
    assert any("RED" in row for row in memory.screen_text(emu))
    press(emu, "DOWN", "DOWN", "A")  # POKéMON, ITEM, RED: the trainer card
    emu.run(60)
    image = emu.screen().convert("RGB")
    assert memory.badges(emu) == badge_byte
    emu.close()
    return image


def test_badge_bits_show_on_the_trainer_card(red_rom_path: Path, bedroom_state: Path) -> None:
    """The game draws each badge from its bit in wObtainedBadges: bit 0 replaces Brock's face
    in slot 1 with the Boulder Badge, bit 1 changes slot 2."""
    from PIL import ImageChops

    none = _trainer_card(red_rom_path, bedroom_state, 0)
    boulder = _trainer_card(red_rom_path, bedroom_state, 0b01)
    cascade = _trainer_card(red_rom_path, bedroom_state, 0b10)
    box_boulder = ImageChops.difference(none, boulder).getbbox()
    box_cascade = ImageChops.difference(none, cascade).getbbox()
    assert box_boulder is not None and box_cascade is not None
    # Both changes are in the badge panel (lower half), Boulder's left of Cascade's.
    assert box_boulder[1] > none.height // 2 and box_cascade[1] > none.height // 2
    assert box_boulder[2] <= box_cascade[0]


def _interrupt_on_call(n: int, monkeypatch: pytest.MonkeyPatch, cls) -> None:
    original = cls.act
    calls = {"n": 0}

    def act(self, obs):
        calls["n"] += 1
        if calls["n"] == n:
            raise KeyboardInterrupt
        return original(self, obs)

    monkeypatch.setattr(cls, "act", act)


@pytest.mark.parametrize(
    "experiment, agent_path",
    [
        ("red_exit_house_scripted.toml", "dunsparce.agents.scripted:ScriptedAgent"),
        ("red_exit_house_llm_stub.toml", "dunsparce.agents.llm:LLMAgent"),
    ],
)
def test_interrupted_red_run_resumes_to_the_same_end(
    workdir: Path, monkeypatch: pytest.MonkeyPatch, experiment: str, agent_path: str
) -> None:
    import importlib

    module, _, name = agent_path.partition(":")
    cls = getattr(importlib.import_module(module), name)
    args = ["run", f"experiments/{experiment}", "--set", 'rom.path=""']
    assert main(args) == 0
    whole = max((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)

    with monkeypatch.context() as patch:
        _interrupt_on_call(4, patch, cls)
        assert main(args) == 0
    broken = max((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)
    assert json.loads((broken / "run.json").read_text())["stop_reason"] == "interrupted"

    assert main(["resume", str(broken)]) == 0
    a, b = (json.loads((r / "run.json").read_text()) for r in (whole, broken))
    assert b["stop_reason"] == "success"
    assert b["final_state_hash"] == a["final_state_hash"]
    assert {k: v for k, v in b["totals"].items() if k != "wall_seconds"} == {
        k: v for k, v in a["totals"].items() if k != "wall_seconds"
    }
    assert len(b["interventions"]) == 1
    assert main(["replay", str(broken)]) == 0


# -- settling ------------------------------------------------------------------------------------


def test_settled_screenshots_show_the_finished_scene(
    red_rom_path: Path, bedroom_state: Path
) -> None:
    from dunsparce.actions.controller import ControllerActions
    from dunsparce.core.types import Action

    controller = ControllerActions(PyBoyEmulator.buttons, settle_quiet_frames=30)
    emu = emulator_at(red_rom_path, bedroom_state)

    def act(*buttons: str) -> None:
        controller.execute(Action("press_buttons", {"buttons": list(buttons)}), emu)

    def letters() -> list[str]:
        return [r.replace("·", "").strip() for r in memory.screen_text(emu)]

    act("RIGHT", *["UP"] * 5)
    act("RIGHT", "RIGHT", "RIGHT")  # onto the stairs: a fade into the ground floor
    assert memory.current_map(emu) == memory.REDS_HOUSE_1F
    settled = emu.screen().tobytes()
    emu.run(120)
    assert emu.screen().tobytes() == settled  # nothing was still fading in

    act(*["DOWN"] * 5)
    act(*["LEFT"] * 4, "DOWN", "DOWN")  # out of the door into Pallet Town
    act(*["RIGHT"] * 5)
    act(*["UP"] * 5)  # stopped by Oak
    for _ in range(4):
        act("B")
        text = letters()
        emu.run(90)
        assert letters() == text  # the text box was complete when the screenshot was taken
    emu.close()


def test_llm_experiments_settle_and_record_it(workdir: Path) -> None:
    assert main(["run", "experiments/red_exit_house_llm_stub.toml", "--set", 'rom.path=""']) == 0
    run = max((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)
    data = json.loads((run / "run.json").read_text())
    assert data["stop_reason"] == "success"
    assert data["assistance"]["action_timing"]["settle"] is True


# -- navigation (docs/NAVIGATION_PLAN.md, N1) ------------------------------------------------


def test_route1_start_is_reproducible_and_outside_the_lab(
    red_rom_path: Path, route1_state: Path, tmp_path: Path
) -> None:
    emu = PyBoyEmulator()
    path, _ = build_state(
        RECIPES["route1_start"],
        emu,
        red_rom_path.read_bytes(),
        SUPPORTED_SHA1,
        "pokemon_red",
        tmp_path,
    )
    assert path.read_bytes() == route1_state.read_bytes()
    assert memory.position(emu) == (memory.PALLET_TOWN, 12, 12)
    assert memory.party_count(emu) == 1 and memory.event(emu, memory.EVENT_GOT_STARTER)
    assert memory.walking_free(emu) and memory.facing(emu) == memory.FACING_DOWN
    emu.close()


def test_tileset_changes_when_leaving_the_house(red_rom_path: Path, bedroom_state: Path) -> None:
    emu = emulator_at(red_rom_path, bedroom_state)
    assert memory.tileset(emu) == memory.TILESET_REDS_HOUSE_2
    press(emu, "RIGHT", *["UP"] * 5, *["RIGHT"] * 3)
    emu.run(60)
    assert memory.current_map(emu) == memory.REDS_HOUSE_1F
    assert memory.tileset(emu) == memory.TILESET_REDS_HOUSE_1
    press(emu, *["DOWN"] * 5, *["LEFT"] * 4, "DOWN", "DOWN")
    emu.run(120)
    assert memory.current_map(emu) == memory.PALLET_TOWN
    assert memory.tileset(emu) == memory.TILESET_OVERWORLD
    emu.close()


def test_facing_follows_the_last_direction(red_rom_path: Path, bedroom_state: Path) -> None:
    emu = emulator_at(red_rom_path, bedroom_state)
    for button, value in (
        ("LEFT", memory.FACING_LEFT),
        ("UP", memory.FACING_UP),
        ("RIGHT", memory.FACING_RIGHT),
        ("DOWN", memory.FACING_DOWN),
    ):
        press(emu, button)
        assert memory.facing(emu) == value, button
    emu.close()


def test_walk_counter_runs_during_a_step(red_rom_path: Path, bedroom_state: Path) -> None:
    emu = emulator_at(red_rom_path, bedroom_state)
    assert memory.walking_free(emu)
    emu.run(8, ("LEFT",))
    assert emu.read(memory.WALK_COUNTER)[0] > 0 and not memory.walking_free(emu)
    emu.run(16)
    assert emu.read(memory.WALK_COUNTER)[0] == 0 and memory.walking_free(emu)
    emu.close()


def test_walking_free_at_menus_text_scripts_and_battle(
    red_rom_path: Path, bedroom_state: Path
) -> None:
    from dunsparce.games.pokemon_red import states

    emu = emulator_at(red_rom_path, bedroom_state)
    assert memory.walking_free(emu)
    press(emu, "START")
    emu.run(20)
    assert emu.read(memory.FONT_LOADED)[0] & 1 and not memory.walking_free(emu)
    press(emu, "B")
    emu.run(20)
    assert memory.walking_free(emu)

    states.walk_out_of_the_house(emu)
    assert memory.walking_free(emu)
    states.walk_until_oak_stops_you(emu)  # "Hey! Wait!": a text box, the D-pad ignored
    assert emu.read(memory.JOY_IGNORE)[0] & memory.D_PAD_MASK
    assert not memory.walking_free(emu)
    scripted = False
    for _ in range(400):  # Oak walks the player to the lab
        press(emu, "B")
        if emu.read(memory.STATUS_FLAGS_5)[0] & 0x80:
            scripted = True
            assert emu.read(memory.SIMULATED_JOYPAD_INDEX)[0] > 0
            assert not memory.walking_free(emu)
        if memory.current_map(emu) == memory.OAKS_LAB:
            break
    assert scripted
    states.follow_oak_to_the_lab(emu)
    assert memory.walking_free(emu)
    states.choose_the_starter(emu)
    assert memory.walking_free(emu) and not memory.in_battle(emu)
    press(emu, "LEFT", "DOWN", "DOWN")
    for _ in range(300):
        if memory.in_battle(emu):
            break
        press(emu, "B")
    assert emu.read(memory.IS_IN_BATTLE)[0] == 2  # a trainer battle
    assert not memory.walking_free(emu)
    emu.close()


def test_nav_geometry_the_player_stands_in_column_4_row_4(
    red_rom_path: Path, bedroom_state: Path
) -> None:
    """A press that only turns the player changes only the player's sprite, which the game
    draws 4 pixels above the player's cell. The cell nav reports at the player's position
    must hold that change."""
    from PIL import ImageChops

    from dunsparce.games.pokemon_red.game import PokemonRed

    emu = emulator_at(red_rom_path, bedroom_state)
    press(emu, "LEFT", "LEFT", *["UP"] * 5, "LEFT")  # (0, 2), facing left, the PC above
    state = PokemonRed().nav(emu)
    assert (state.area, state.x, state.y) == (memory.REDS_HOUSE_2F, 0, 2)
    before = emu.screen().convert("RGB")
    press(emu, "UP")
    emu.run(30)
    assert memory.position(emu)[1:] == (0, 2) and memory.facing(emu) == memory.FACING_UP
    box = ImageChops.difference(before, emu.screen().convert("RGB")).getbbox()
    assert box is not None
    (cell,) = [c for c in state.cells if (c.x, c.y) == (state.x, state.y)]
    left, top, right, bottom = cell.rect
    assert left <= box[0] and box[2] <= right and top - 4 <= box[1] and box[3] <= bottom
    assert cell.rect == (64, 64, 80, 80)
    emu.close()


def test_nav_cells_keep_their_kind_when_the_view_scrolls(
    red_rom_path: Path, route1_state: Path
) -> None:
    from dunsparce.games.pokemon_red.game import PokemonRed

    game = PokemonRed()
    emu = emulator_at(red_rom_path, route1_state)
    first = {(c.x, c.y): c.kind for c in game.nav(emu).cells}
    assert len(first) == 90
    press(emu, "RIGHT")
    second = {(c.x, c.y): c.kind for c in game.nav(emu).cells}
    assert set(first) != set(second)
    shared = set(first) & set(second)
    assert len(shared) == 81
    # Only background tiles: the same map cell has the same kind wherever it is on screen.
    assert all(first[p] == second[p] for p in shared)
    press(emu, "START")
    emu.run(20)
    menu = game.nav(emu)
    assert not menu.free and menu.cells == ()
    emu.close()


def test_screen_grid_labels_name_the_players_x_and_y_and_skip_menus(
    red_rom_path: Path, route1_state: Path, tmp_path: Path
) -> None:
    """N4: the label over the player's column is the player's x, the one beside the player's
    row is the player's y; with the start menu open nothing is drawn."""
    import io

    from PIL import Image, ImageChops

    from dunsparce.observations.screen import ScreenObservation, grid_labels

    game = PokemonRed()
    emu = emulator_at(red_rom_path, route1_state)
    plain, grid = ScreenObservation(scale=3), ScreenObservation(scale=3, grid=True)

    def shown(observer: ScreenObservation) -> Image.Image:
        data = observer.observe(emu, game)["screen"].data
        return Image.open(io.BytesIO(data)).convert("RGB")

    for buttons in ((), ("RIGHT",), ("LEFT", "LEFT", "UP")):
        press(emu, *buttons)
        emu.run(30)
        state = game.nav(emu)
        assert state.free
        (me,) = [c for c in state.cells if (c.x, c.y) == (state.x, state.y)]
        labels = grid_labels(state, 3)
        (over,) = [lb for lb in labels if lb.axis == "x" and lb.cell[0] == me.rect[0] * 3]
        (beside,) = [lb for lb in labels if lb.axis == "y" and lb.cell[1] == me.rect[1] * 3]
        assert (over.text, beside.text) == (str(state.x), str(state.y))
        assert ImageChops.difference(shown(plain), shown(grid)).getbbox() is not None
    shown(grid).save(tmp_path / "grid.png")  # for a look by eye when debugging

    press(emu, "START")
    emu.run(20)
    assert not game.nav(emu).free
    assert ImageChops.difference(shown(plain), shown(grid)).getbbox() is None
    emu.close()


def test_scripted_bump_run_counts_two_blocked_one_repeat(
    workdir: Path, route1_state: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for suffix in (".state", ".json"):
        shutil.copy(route1_state.with_suffix(suffix), workdir / "states" / "pokemon_red")
    args = ["run", "experiments/red_viridian_bump_scripted.toml", "--set", 'rom.path=""']
    assert main(args) == 0
    data = last_manifest(workdir)
    nav = data["totals"]["navigation"]
    assert (nav["blocked"], nav["repeats_within_action"], nav["repeats_across_decisions"]) == (
        2,
        1,
        0,
    )
    assert nav["moved"] == 4
    assert "navigation: 2 blocked presses (repeats: 1 within an action" in capsys.readouterr().out
    run = max((workdir / "runs").iterdir(), key=lambda p: p.stat().st_mtime)
    assert main(["replay", str(run)]) == 0


# -- N2: closed-loop sequences ---------------------------------------------------------------


def closed_loop():
    from dunsparce.actions.controller import ControllerActions
    from dunsparce.games.pokemon_red.game import PokemonRed

    return ControllerActions(
        PyBoyEmulator.buttons, stop_on_blocked=True, report_presses=True, nav=PokemonRed().nav
    )


def sequence(controller, emu, *buttons: str):
    from dunsparce.core.types import Action

    controller.execute(Action("press_buttons", {"buttons": list(buttons)}), emu)
    return controller.last_report


def test_closed_loop_stops_at_the_fence_and_jumps_ledges(
    red_rom_path: Path, route1_state: Path
) -> None:
    controller = closed_loop()
    emu = emulator_at(red_rom_path, route1_state)
    report = sequence(controller, emu, "DOWN", "DOWN", "DOWN")
    assert report.stopped == "blocked" and len(report.presses) == 1
    sequence(controller, emu, "LEFT", "LEFT", "LEFT", *["UP"] * 6, "RIGHT")
    report = sequence(controller, emu, *["UP"] * 10)  # onto Route 1: the area changes
    assert report.stopped == "area_changed"
    assert memory.current_map(emu) == memory.ROUTE_1
    for _ in range(3):
        sequence(controller, emu, *["UP"] * 10)
    assert memory.position(emu) == (memory.ROUTE_1, 10, 28)  # below the ledge
    report = sequence(controller, emu, "UP", "UP")
    assert report.stopped == "blocked" and len(report.presses) == 1  # the ledge, from below
    sequence(controller, emu, "LEFT", "LEFT", "UP", "UP", "RIGHT", "RIGHT")
    assert memory.position(emu) == (memory.ROUTE_1, 10, 26)  # above it
    report = sequence(controller, emu, "DOWN", "DOWN")  # the jump takes longer than a press
    assert report.stopped is None
    assert [p.after for p in report.presses] == [
        (memory.ROUTE_1, 10, 28),
        (memory.ROUTE_1, 10, 29),
    ]
    emu.close()


def test_closed_loop_never_cuts_presses_through_text(
    red_rom_path: Path, bedroom_state: Path
) -> None:
    from dunsparce.games.pokemon_red import states

    controller = closed_loop()
    emu = emulator_at(red_rom_path, bedroom_state)
    states.walk_out_of_the_house(emu)
    states.walk_until_oak_stops_you(emu)
    report = sequence(controller, emu, *["B"] * 10)
    assert report.stopped is None and len(report.presses) == 10
    assert all(p.outcome is None for p in report.presses)
    emu.close()
