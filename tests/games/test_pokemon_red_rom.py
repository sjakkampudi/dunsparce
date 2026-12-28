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
