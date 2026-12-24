"""Hello world with PyBoy.

uv run main.py             # smoke test: blank cartridge, no window
uv run main.py path/to.gb  # play a ROM in a window
"""

import io
import sys

from pyboy import PyBoy


def smoke_test():
    rom = bytearray(32 * 1024)
    rom[0x14D] = 0xE7  # header checksum PyBoy expects for an all-zero header
    pyboy = PyBoy(io.BytesIO(rom), window="null")
    pyboy.set_emulation_speed(0)  # no 60 fps limit
    pyboy.tick(60)
    print(f"Hello, PyBoy! Ran {pyboy.frame_count} frames, screen {pyboy.screen.ndarray.shape}")
    pyboy.stop(save=False)


def play(rom_path):
    pyboy = PyBoy(rom_path)
    print(f"Hello, {pyboy.cartridge_title}!")
    while pyboy.tick():
        pass
    pyboy.stop()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        play(sys.argv[1])
    else:
        smoke_test()
