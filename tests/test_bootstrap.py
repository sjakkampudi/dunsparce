import hashlib

import pytest

from dunsparce import pokemon_red
from dunsparce.cli import install_rom


@pytest.fixture
def fake_rom(monkeypatch):
    data = b"x" * 64
    monkeypatch.setattr(pokemon_red, "ROM_SIZE", len(data))
    monkeypatch.setattr(pokemon_red, "ROM_SHA1", hashlib.sha1(data).hexdigest())
    return data


def test_finds_the_right_rom_and_leaves_the_original(tmp_path, fake_rom):
    home, destination = tmp_path / "home", tmp_path / "roms" / "red.gb"
    original = home / "Downloads" / "games" / "Red.GB"
    original.parent.mkdir(parents=True)
    original.write_bytes(fake_rom)
    (home / "Downloads" / "decoy.gb").write_bytes(b"y" * 64)

    assert install_rom(None, home, destination)
    assert destination.read_bytes() == original.read_bytes() == fake_rom
    assert install_rom(None, tmp_path / "empty", destination)  # already installed


def test_reports_a_missing_rom(tmp_path, fake_rom):
    assert not install_rom(None, tmp_path, tmp_path / "roms" / "red.gb")


def test_rejects_the_wrong_file(tmp_path, fake_rom):
    wrong = tmp_path / "wrong.gb"
    wrong.write_bytes(b"y" * 64)
    with pytest.raises(SystemExit, match="SHA-1"):
        install_rom(wrong, tmp_path, tmp_path / "roms" / "red.gb")
