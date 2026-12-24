"""Search wait times at the nickname prompt for a starter with shiny DVs."""

import multiprocessing as mp
from collections.abc import Iterator
from pathlib import Path

from dunsparce.emulator import Emulator
from dunsparce.pokemon_red import Pokemon
from dunsparce.starter import Starter, decline_nickname, go_to_nickname_prompt

CHUNK = 200

_emulator: Emulator
_prompt: bytes


def _start_worker(rom: Path, prompt: bytes) -> None:
    global _emulator, _prompt
    _emulator, _prompt = Emulator(rom), prompt


def _try_chunk(first: int) -> list[Pokemon]:
    """The starter for each wait in the chunk. Moves the saved state forward one frame
    per attempt, so late waits cost no more than early ones."""
    _emulator.restore(_prompt)
    _emulator.wait(first)
    results = []
    for _ in range(CHUNK):
        state = _emulator.snapshot()
        results.append(decline_nickname(_emulator))
        _emulator.restore(state)
        _emulator.wait(1)
    return results


def attempts(
    rom: Path, starter: Starter, limit: int, workers: int
) -> Iterator[tuple[int, Pokemon]]:
    """Yield (wait, starter) in order of wait, for every wait below `limit`."""
    with Emulator(rom) as emulator:
        go_to_nickname_prompt(emulator, starter)
        prompt = emulator.snapshot()
    with mp.get_context("spawn").Pool(workers, _start_worker, (rom, prompt)) as pool:
        starts = range(0, limit, CHUNK)
        for first, results in zip(starts, pool.imap(_try_chunk, starts)):
            yield from list(enumerate(results, first))[: limit - first]


def replay(emulator: Emulator, starter: Starter, wait: int) -> Pokemon:
    """Reproduce an attempt from power-on in a fresh emulator."""
    go_to_nickname_prompt(emulator, starter)
    emulator.wait(wait)
    return decline_nickname(emulator)
