# Dunsparce

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run main.py                   # smoke test, no ROM needed
uv run main.py roms/red.gb       # play your own ROM in a window
```

ROMs are not included, and `.gb`/`.gbc` files are gitignored.

Default controls: arrow keys, `A` = A, `S` = B, `Return` = Start, `Backspace` = Select.
