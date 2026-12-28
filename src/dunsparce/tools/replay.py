"""Re-execute a recorded run from its start state and verify it, step by step.

Replay reproduces the game, not the model: actions and thoughts are read from the trace and
nothing is re-inferred.
"""

from __future__ import annotations

import copy
import hashlib
import math
import textwrap
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from dunsparce.agents.replay import ReplayAgent
from dunsparce.core.config import ConfigError, assemble
from dunsparce.core.runner import Runner
from dunsparce.core.states import write_state
from dunsparce.core.types import Limits
from dunsparce.tools.runs import RunRecord

MAX_VIDEO_FRAMES = 1500


@dataclass
class ReplayOutcome:
    replayed: int
    recorded: int
    mismatch: tuple[int, str, str] | None  # step, recorded hash, replayed hash
    stop_reason: str
    saved_state: Path | None = None
    video: Path | None = None


class FrameRecorder:
    """Wraps an emulator and keeps every `every`-th emulated frame, with a caption.

    It advances one frame at a time; adapters render the last frame of every `run`, so this
    gives the same states as advancing in larger steps (the emulator contract checks it).
    """

    def __init__(self, inner: Any, every: int) -> None:
        self._inner = inner
        self.every = max(1, every)
        self.frames: list[tuple[Image.Image, str]] = []
        self.caption = ""
        self._count = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def run(self, frames: int, held: Collection[str] = ()) -> None:
        for _ in range(frames):
            self._inner.run(1, held)
            self._count += 1
            if self._count % self.every == 0:
                self.frames.append((self._inner.screen().convert("RGB"), self.caption))


def replay_run(
    record: RunRecord,
    *,
    window: bool = False,
    speed: float | None = None,
    to_step: int | None = None,
    save_state: Path | None = None,
    video: Path | None = None,
    echo: Callable[[str], None] | None = None,
) -> ReplayOutcome:
    manifest = record.manifest
    recorded = record.steps
    if to_step is not None and not 0 <= to_step <= len(recorded):
        raise ConfigError([f"--to-step {to_step}: the run has {len(recorded)} steps"])
    target = len(recorded) if to_step is None else to_step

    start_path = record.path / "start.state"
    if not start_path.is_file():
        raise ConfigError([f"{record.path} has no start.state; it cannot be replayed"])
    start = start_path.read_bytes()
    if manifest.get("start_state_sha256") not in (None, hashlib.sha256(start).hexdigest()):
        raise ConfigError([f"{start_path} does not match the hash recorded in run.json"])

    raw = copy.deepcopy(manifest.get("config") or {})
    emulator_options = raw.setdefault("emulator", {})
    if window:
        emulator_options["window"] = True
        if speed is not None:
            emulator_options["speed"] = speed
    elif "window" in emulator_options:
        emulator_options["window"] = False
    assembly = assemble(raw, start_state=(start, {"type": "replay", "of": record.run_id}))
    try:
        recorded_rom = (manifest.get("rom") or {}).get("sha1")
        if recorded_rom and recorded_rom != assembly.rom_info.sha1:
            message = (
                f"ROM mismatch: the run used {recorded_rom}, "
                f"the configured ROM is {assembly.rom_info.sha1}"
            )
            raise ConfigError([message])
        recorder = None
        if video is not None:
            total = (manifest.get("totals") or {}).get("frames") or 0
            recorder = FrameRecorder(
                assembly.emulator, every=max(2, math.ceil(total / MAX_VIDEO_FRAMES))
            )
            assembly.emulator = recorder

        def on_act(position: int, event: Mapping[str, Any]) -> None:
            action = _format_action(event.get("action", {}))
            thought = event.get("thought") or ""
            if recorder is not None:
                recorder.caption = f"step {position}: {action}\n{thought}"
            if echo is not None:
                echo(f"step {position:>4} {action}" + (f"  | {thought}" if thought else ""))

        assembly.agent.close()
        assembly.agent = ReplayAgent(recorded[:target], record.run_id, on_act)
        runner = Runner(
            assembly.environment(),
            assembly.agent,
            assembly.scenario,
            Limits(steps=max(target, 1), consecutive_invalid=target + 1),
            rom=assembly.rom,
            start_state=start,
            seed=assembly.config.seed,
        )
        result = runner.run() if target > 0 else None

        hashes = result.step_hashes if result is not None else []
        mismatch = None
        for i, (expected, got) in enumerate(zip(recorded[:target], hashes, strict=False), start=1):
            if expected.get("state_hash") != got:
                mismatch = (i, expected.get("state_hash"), got)
                break
        if mismatch is None and len(hashes) < target:
            mismatch = (len(hashes) + 1, recorded[len(hashes)].get("state_hash"), "(not reached)")

        outcome = ReplayOutcome(
            replayed=len(hashes),
            recorded=len(recorded),
            mismatch=mismatch,
            stop_reason=result.stop_reason.value if result is not None else "none",
        )
        if save_state is not None and mismatch is None:
            write_state(
                save_state,
                assembly.emulator,
                rom_sha1=assembly.rom_info.sha1,
                game_id=assembly.game.id,
                made_by=f"dunsparce replay {record.path} --to-step {target}",
                description=f"Step {target} of run {record.run_id}.",
            )
            outcome.saved_state = save_state
        if recorder is not None and video is not None:
            write_gif(
                recorder.frames, video, frame_ms=round(1000 * recorder.every / 60 / (speed or 1))
            )
            outcome.video = video
        return outcome
    finally:
        assembly.close()


def _format_action(action: Mapping[str, Any]) -> str:
    args = ", ".join(f"{k}={v!r}" for k, v in (action.get("args") or {}).items())
    return f"{action.get('name')}({args})"


def write_gif(
    frames: list[tuple[Image.Image, str]], path: Path, frame_ms: int, scale: int = 2
) -> None:
    if not frames:
        raise ConfigError(["nothing to put in the video: the replay advanced no frames"])
    font = ImageFont.load_default(size=11 * scale // 2 + 4)
    width = frames[0][0].width * scale
    caption_height = 80
    rendered = []
    cache: dict[str, Image.Image] = {}
    for image, caption in frames:
        if caption not in cache:
            panel = Image.new("RGB", (width, caption_height), (16, 16, 16))
            draw = ImageDraw.Draw(panel)
            lines = []
            for part in caption.split("\n"):
                lines.extend(textwrap.wrap(part, width=width // 7) or [""])
            draw.multiline_text(
                (6, 4), "\n".join(lines[:4]), fill=(235, 235, 235), font=font, spacing=2
            )
            cache[caption] = panel
        frame = Image.new("RGB", (width, image.height * scale + caption_height))
        frame.paste(image.resize((width, image.height * scale), Image.Resampling.NEAREST), (0, 0))
        frame.paste(cache[caption], (0, image.height * scale))
        rendered.append(frame)
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered[0].save(
        path, save_all=True, append_images=rendered[1:], duration=max(frame_ms, 20), loop=0
    )
