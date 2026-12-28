"""Shared pytest configuration: `rom` and `live` tests are skipped by default."""

from __future__ import annotations

import os

import pytest


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    markexpr = config.getoption("-m") or ""
    for item in items:
        if "rom" in item.keywords and "rom" not in markexpr:
            item.add_marker(pytest.mark.skip(reason="rom test: run with -m rom"))
        if "live" in item.keywords and (
            "live" not in markexpr or os.environ.get("DUNSPARCE_LIVE") != "1"
        ):
            item.add_marker(
                pytest.mark.skip(reason="live test: needs -m live and DUNSPARCE_LIVE=1")
            )
