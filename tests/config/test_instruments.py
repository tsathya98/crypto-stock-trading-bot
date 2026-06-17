"""Tests for app/config/instruments.py."""

import pytest

from app.config.enums import StrategyName
from app.config.instruments import INSTRUMENTS, sector_of


@pytest.mark.parametrize(
    ("symbol", "expected"),
    [("RELIANCE", "ENERGY"), ("HDFCBANK", "BANK"), ("UNKNOWN", "OTHER")],
)
def test_sector_of(symbol, expected):
    """sector_of returns the configured sector and OTHER for unknowns."""
    assert sector_of(symbol) == expected


def test_universe_assignments_are_valid():
    """Every instrument has a sector and a registered strategy."""
    for info in INSTRUMENTS.values():
        assert info["sector"]
        assert isinstance(info["strategy"], StrategyName)
