"""Tests for app/engine/crypto_walkforward.py — rolling in-sample/out-of-sample analysis."""

from app.engine import crypto_walkforward

_GRID = {"ema_regime": [20], "rsi_buy": [55], "atr_trail_mult": [3.0], "min_confidence": [0.5]}


def _candles(closes):
    """Build OHLCV candle dicts from a close-price series."""
    return [
        {"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1, "time": i}
        for i, c in enumerate(closes)
    ]


def test_walk_forward_returns_out_of_sample_metrics():
    """A multi-window series yields stitched OOS metrics and a per-window param log."""
    candles = _candles(
        [100.0 + i for i in range(80)] + [180.0 - i for i in range(80)]
    )  # up then down
    wf = crypto_walkforward.walk_forward(candles, grid=_GRID, train=60, test=20)
    assert wf["n_windows"] >= 1
    assert {"oos_return_pct", "oos_buy_hold_pct", "beats_buy_hold", "oos_win_rate"} <= wf.keys()
    assert all("params" in w and "test_return_pct" in w for w in wf["windows"])


def test_walk_forward_no_windows_when_series_too_short():
    """Fewer bars than train+test produces zero windows rather than erroring."""
    wf = crypto_walkforward.walk_forward(_candles([100.0] * 30), grid=_GRID, train=60, test=20)
    assert wf["n_windows"] == 0 and wf["windows"] == []


_REVERSION_GRID = {
    "mode": ["reversion"],
    "rsi_oversold": [35],
    "reversion_regime": [False],
    "ema_regime": [20],
    "atr_trail_mult": [3.0],
    "min_confidence": [0.4],
}


def test_walk_forward_reversion_mode_with_take_profit():
    """Reversion mode + take_profit runs end-to-end on an oscillating series."""
    closes = []
    for _ in range(8):
        closes += [100.0 - i for i in range(10)] + [
            90.0 + i for i in range(10)
        ]  # saw-tooth dips/bounces
    wf = crypto_walkforward.walk_forward(
        _candles(closes), grid=_REVERSION_GRID, train=60, test=20, take_profit=True
    )
    assert wf["n_windows"] >= 1
    assert wf["oos_trades"] >= 1 and "oos_return_pct" in wf


_SLOWTREND_GRID = {
    "mode": ["slowtrend"],
    "ema_regime": [20],
    "atr_trail_mult": [3.0],
    "min_confidence": [0.0],
}
_VOLREGIME_GRID = {
    "ema_regime": [20],
    "rsi_buy": [55],
    "atr_trail_mult": [3.0],
    "min_confidence": [0.5],
    "use_vol_regime": [True],
    "vol_regime_max": [0.05],
}


def test_walk_forward_slowtrend_exit_on_signal():
    """Slowtrend grid + exit_on_signal (edge-hunt #5) walk-forwards end-to-end on an up/down series."""
    candles = _candles([100.0 + i for i in range(80)] + [180.0 - i for i in range(80)])
    wf = crypto_walkforward.walk_forward(
        candles, grid=_SLOWTREND_GRID, train=60, test=20, exit_on_signal=True
    )
    assert wf["n_windows"] >= 1 and "oos_return_pct" in wf


def test_walk_forward_volregime_grid():
    """Volatility-gated trend grid (edge-hunt #7) walk-forwards end-to-end."""
    candles = _candles([100.0 + i for i in range(80)] + [180.0 - i for i in range(80)])
    wf = crypto_walkforward.walk_forward(candles, grid=_VOLREGIME_GRID, train=60, test=20)
    assert wf["n_windows"] >= 1 and "oos_return_pct" in wf


_EMACROSS_GRID = {
    "mode": ["emacross"],
    "ema_fast": [9],
    "ema_slow": [21],
    "atr_trail_mult": [3.0],
    "min_confidence": [0.0],
}


def test_walk_forward_emacross_warmup_from_slow_ema():
    """Emacross grid (edge-hunt #9) sets warmup from the slow EMA (no ema_regime key) and runs end-to-end."""
    candles = _candles([100.0 + i for i in range(80)] + [180.0 - i for i in range(80)])
    wf = crypto_walkforward.walk_forward(
        candles, grid=_EMACROSS_GRID, train=60, test=20, exit_on_signal=True
    )
    assert wf["n_windows"] >= 1 and "oos_return_pct" in wf
