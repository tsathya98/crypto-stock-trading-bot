"""Tests for app/engine/crypto_signal.py — the deterministic EMA/RSI signal."""

import pytest

from app.engine.crypto_signal import analyze_candles, ema, ema_series, macd


def _candles(closes, volume=1):
    """OHLCV dicts (oldest first) with a small range around each close."""
    return [
        {"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": volume} for c in closes
    ]


@pytest.mark.parametrize(
    "closes,expected",
    [
        ([100.0] * 10, "FLAT"),  # too little history (< 50)
        ([100.0] * 60, "FLAT"),  # flat trend + neutral RSI
        ([100.0 + i for i in range(60)], "BUY"),  # rising -> above EMA50 + trend up + RSI 100
        ([100.0 - i for i in range(60)], "SELL"),  # falling -> trend down + RSI 0
    ],
)
def test_analyze_side(closes, expected):
    """The fused EMA/RSI read maps trend+momentum agreement to a side."""
    assert analyze_candles(_candles(closes))["side"] == expected


def test_ema_series_length_and_tail():
    """ema_series returns one value per step and ends at the scalar ema()."""
    vals = [float(i) for i in range(1, 40)]
    series = ema_series(vals, 9)
    assert len(series) == len(vals) - 9 + 1
    assert series[-1] == pytest.approx(ema(vals, 9))


def test_macd_accelerating_uptrend_positive_and_guard():
    """MACD line sits above its signal in an accelerating uptrend; thin history returns zeros."""
    line, sig = macd([100.0 * 1.02**i for i in range(80)])
    assert line > sig
    assert macd([1.0, 2.0]) == (0.0, 0.0)


@pytest.mark.parametrize(
    "closes,params,expected",
    [
        (
            [100.0 * 1.02**i for i in range(60)],
            {"use_macd": True},
            "BUY",
        ),  # MACD confirms accel. uptrend
        (
            [100.0 + i for i in range(60)],
            {"ema_regime": 200},
            "FLAT",
        ),  # needs 200 bars, only 60 → FLAT
    ],
)
def test_analyze_params_override(closes, params, expected):
    """analyze_candles honours per-call parameter overrides."""
    assert analyze_candles(_candles(closes), params)["side"] == expected


def test_use_volume_gate_blocks_buy():
    """With use_volume on, a below-average last bar volume blocks an otherwise-BUY signal."""
    candles = _candles([100.0 + i for i in range(60)], volume=100)
    candles[-1]["volume"] = 1  # last bar volume far below its average
    assert analyze_candles(candles, {"use_volume": True})["side"] == "FLAT"
    assert analyze_candles(candles)["side"] == "BUY"  # without the gate it still buys


def test_reversion_mode_buys_oversold():
    """Reversion buys an oversold dip; momentum mode reads the same series as SELL."""
    closes = [100.0 - i for i in range(60)]  # falling → RSI ~0 (oversold), price below EMA50
    assert (
        analyze_candles(_candles(closes), {"mode": "reversion", "reversion_regime": False})["side"]
        == "BUY"
    )
    assert (
        analyze_candles(_candles(closes), {"mode": "reversion", "reversion_regime": True})["side"]
        == "FLAT"
    )  # not in uptrend
    assert analyze_candles(_candles(closes))["side"] == "SELL"  # momentum mode


def test_slowtrend_mode_follows_regime():
    """Slowtrend (edge-hunt #5) buys above the long regime EMA and signals exit below it."""
    assert (
        analyze_candles(_candles([100.0 + i for i in range(60)]), {"mode": "slowtrend"})["side"]
        == "BUY"
    )
    assert (
        analyze_candles(_candles([160.0 - i for i in range(60)]), {"mode": "slowtrend"})["side"]
        == "SELL"
    )


def test_vol_regime_gate_blocks_buy():
    """Volatility gating (edge-hunt #7) blocks an otherwise-BUY when ATR/price exceeds the ceiling."""
    closes = [100.0 + i for i in range(60)]
    assert (
        analyze_candles(_candles(closes), {"use_vol_regime": True, "vol_regime_max": 0.001})["side"]
        == "FLAT"
    )
    assert analyze_candles(_candles(closes))["side"] == "BUY"  # without the gate it still buys


def test_emacross_mode_follows_cross():
    """Emacross (edge-hunt #9) buys while the fast EMA leads the slow and exits on the down-cross."""
    assert (
        analyze_candles(_candles([100.0 + i for i in range(60)]), {"mode": "emacross"})["side"]
        == "BUY"
    )
    assert (
        analyze_candles(_candles([160.0 - i for i in range(60)]), {"mode": "emacross"})["side"]
        == "SELL"
    )
    # A 50/200 golden-cross needs 200 bars of history; 60 is not enough → FLAT (guarded by the deepest EMA).
    assert (
        analyze_candles(
            _candles([100.0 + i for i in range(60)]),
            {"mode": "emacross", "ema_fast": 50, "ema_slow": 200},
        )["side"]
        == "FLAT"
    )
