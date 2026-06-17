"""Tests for app/engine/crypto_signal.py — the deterministic EMA/RSI signal."""

import pytest

from app.engine.crypto_signal import analyze_candles


def _candles(closes):
    """OHLCV dicts (oldest first) with a small range around each close."""
    return [{"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1} for c in closes]


@pytest.mark.parametrize(
    "closes,expected",
    [
        ([100.0] * 10, "FLAT"),                          # too little history
        ([100.0] * 30, "FLAT"),                          # flat trend + neutral RSI
        ([100.0 + i for i in range(30)], "BUY"),         # rising -> trend up + RSI 100
        ([100.0 - i for i in range(30)], "SELL"),        # falling -> trend down + RSI 0
    ],
)
def test_analyze_side(closes, expected):
    """The fused EMA/RSI read maps trend+momentum agreement to a side."""
    assert analyze_candles(_candles(closes))["side"] == expected
