"""Shared session-scoped fixtures for fast offline backend tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.data import SectorData, load_sector_data

KHERSON_DIR = Path(__file__).resolve().parent.parent / "data" / "kherson"


@pytest.fixture(scope="session")
def sector_data() -> SectorData:
    return load_sector_data(KHERSON_DIR)
