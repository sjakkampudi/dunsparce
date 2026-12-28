"""A tiny Game Boy cartridge, assembled here, so emulator tests need no commercial ROM.

The program loops forever: it reads the joypad and stores the held buttons at 0xC000
(bit set = held), and increments 0xC001 on every pass so that state changes with time.

Byte layout of 0xC000: bit 0 A, 1 B, 2 SELECT, 3 START, 4 RIGHT, 5 LEFT, 6 UP, 7 DOWN.
"""

from __future__ import annotations

JOYPAD_ADDR = 0xC000
COUNTER_ADDR = 0xC001
JOYPAD_BITS = {
    "A": 0,
    "B": 1,
    "SELECT": 2,
    "START": 3,
    "RIGHT": 4,
    "LEFT": 5,
    "UP": 6,
    "DOWN": 7,
}

# The boot ROM refuses to start a cartridge whose header lacks this bitmap.
_LOGO = bytes.fromhex(
    "CEED6666CC0D000B03730083000C000D0008111F8889000EDCCC6EE6DDDDD999"
    "BBBB67636E0EECCCDDDC999FBBB9333E"
)

_PROGRAM = bytes(
    [
        # loop:
        0x3E, 0x20,        # ld a, $20        select the direction keys
        0xE0, 0x00,        # ldh ($00), a
        0xF0, 0x00,        # ldh a, ($00)
        0xF0, 0x00,        # ldh a, ($00)     read twice to let the lines settle
        0x2F,              # cpl              pressed keys read as 0
        0xE6, 0x0F,        # and $0F
        0xCB, 0x37,        # swap a           directions into the high nibble
        0x47,              # ld b, a
        0x3E, 0x10,        # ld a, $10        select the action buttons
        0xE0, 0x00,        # ldh ($00), a
        0xF0, 0x00,        # ldh a, ($00)
        0xF0, 0x00,        # ldh a, ($00)
        0xF0, 0x00,        # ldh a, ($00)
        0x2F,              # cpl
        0xE6, 0x0F,        # and $0F
        0xB0,              # or b
        0xEA, 0x00, 0xC0,  # ld ($C000), a
        0x21, 0x01, 0xC0,  # ld hl, $C001
        0x34,              # inc (hl)
        0x18, 0x00,        # jr loop          offset patched below
    ]
)  # fmt: skip


def build_rom() -> bytes:
    """Return a valid 32 KiB ROM-only cartridge running the joypad program."""
    rom = bytearray(0x8000)
    rom[0x100:0x104] = bytes([0x00, 0xC3, 0x50, 0x01])  # nop; jp $0150
    rom[0x104:0x134] = _LOGO
    rom[0x134:0x13F] = b"DUNSPARCE\0\0"
    rom[0x147] = 0x00  # ROM only
    rom[0x148] = 0x00  # 32 KiB
    rom[0x149] = 0x00  # no cartridge RAM
    program = bytearray(_PROGRAM)
    program[-1] = (-len(program)) & 0xFF  # jr back to the start of the loop
    rom[0x150 : 0x150 + len(program)] = program
    checksum = 0
    for byte in rom[0x134:0x14D]:
        checksum = (checksum - byte - 1) & 0xFF
    rom[0x14D] = checksum
    return bytes(rom)
