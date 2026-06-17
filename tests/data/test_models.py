"""Tests for app/data/models.py."""

import dataclasses

import pytest


def test_candle_is_immutable(make_candle):
    """Candles are frozen value objects."""
    candle = make_candle(close=101.0)
    assert candle.close == 101.0
    with pytest.raises(dataclasses.FrozenInstanceError):
        candle.close = 1.0
