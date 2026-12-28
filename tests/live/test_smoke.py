"""Live smoke test: five decisions of Claude Haiku 5.5 on exit_house, capped at $0.05.

Costs real money. Runs only with `-m live` and DUNSPARCE_LIVE=1, and needs
ANTHROPIC_API_KEY, the ROM and the bedroom state:

    DUNSPARCE_LIVE=1 uv run --env-file .env pytest -m live -v
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from dunsparce.cli import main
from dunsparce.games.pokemon_red.game import SUPPORTED_SHA1

pytestmark = pytest.mark.live
ROOT = Path(__file__).resolve().parents[2]
STEPS, CAP = 5, "0.05"


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.fail("ANTHROPIC_API_KEY is not set (try: uv run --env-file .env pytest -m live)")
    rom = Path(os.environ.get("DUNSPARCE_ROM") or ROOT / "roms" / "pokemon_red.gb")
    if not rom.is_file() or hashlib.sha1(rom.read_bytes()).hexdigest() != SUPPORTED_SHA1:
        pytest.fail(f"the supported Pokémon Red ROM is not at {rom}")
    shutil.copytree(ROOT / "experiments", tmp_path / "experiments")
    monkeypatch.setenv("DUNSPARCE_ROM", str(rom))
    monkeypatch.chdir(tmp_path)
    assert main(["state", "build", "pokemon_red/bedroom", "--rom", str(rom)]) == 0
    return tmp_path


def test_five_live_decisions(workdir: Path) -> None:
    code = main(
        [
            "run",
            "experiments/red_exit_house_haiku.toml",
            "--set",
            'rom.path=""',
            "--set",
            f"limits.steps={STEPS}",
            "--set",
            f"limits.spend_usd={CAP}",
            "--label",
            "live-smoke",
        ]
    )
    assert code == 0
    (run,) = (workdir / "runs").iterdir()
    manifest = json.loads((run / "run.json").read_text())
    events = [json.loads(line) for line in (run / "events.jsonl").read_text().splitlines()]
    steps = [e for e in events if e["type"] == "step"]

    assert manifest["stop_reason"] in ("step_limit", "success"), manifest.get("error")
    assert manifest["agent"].get("reported_model"), "the provider's model name was not recorded"
    assert steps, "no decisions were made"
    assert len(steps) <= STEPS
    for step in steps:
        assert step["action_error"] is None, f"step {step['step']}: {step['action_error']}"
        assert step["thought"], f"step {step['step']} has no stated thought"
        assert step["usage"]["cost_usd"] is not None, f"step {step['step']} has unknown cost"
    total = Decimal(manifest["totals"]["cost_usd"])
    assert Decimal(0) < total < Decimal(CAP) * 2  # the cap can overshoot by one decision

    print(f"\nrun: {run}")
    print(f"reported model: {manifest['agent']['reported_model']}")
    totals = manifest["totals"]
    print(
        f"per decision: {totals['input_tokens'] / len(steps):.0f} input tokens, "
        f"{totals['output_tokens'] / len(steps):.0f} output tokens, "
        f"${total / len(steps):.5f}"
    )
