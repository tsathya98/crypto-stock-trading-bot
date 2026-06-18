"""Tests for app/engine/crypto_backtest.py — the historical signal backtester."""

from app.engine.crypto_backtest import backtest_market


def _candles(closes):
    """OHLCV dicts (oldest first) with a small range around each close."""
    return [
        {"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1, "time": i}
        for i, c in enumerate(closes)
    ]


def test_uptrend_enters_and_profits():
    """A steady uptrend yields a BUY entry held to a profitable close, with risk metrics."""
    m = backtest_market(_candles([100.0 + i for i in range(90)]), fee_pct=0.0, min_confidence=0.5)
    assert m["trades"] >= 1
    assert m["return_pct"] > 0
    assert set(m) >= {
        "bars",
        "trades",
        "win_rate",
        "net_pnl",
        "return_pct",
        "buy_hold_pct",
        "max_drawdown_pct",
        "beats_buy_hold",
        "cagr_pct",
        "sharpe",
        "sortino",
        "calmar",
        "volatility_pct",
        "exposure_pct",
        "equity",
    }
    assert (
        m["sharpe"] > 0 and 0 < m["exposure_pct"] <= 100
    )  # a profitable held long → positive Sharpe + exposure


def test_downtrend_never_enters():
    """A pure downtrend never triggers a long (spot can't short) → flat, no loss."""
    m = backtest_market(_candles([200.0 - i for i in range(90)]), min_confidence=0.5)
    assert m["trades"] == 0
    assert m["return_pct"] == 0.0


def test_fees_reduce_return():
    """Charging a fee on both legs lowers the net return vs zero-fee."""
    closes = [100.0 + i for i in range(90)]
    free = backtest_market(_candles(closes), fee_pct=0.0, min_confidence=0.5)
    fee = backtest_market(_candles(closes), fee_pct=1.0, min_confidence=0.5)
    assert fee["return_pct"] < free["return_pct"]


def test_thin_history_no_trades():
    """Fewer bars than the warmup produces a clean empty result, no crash."""
    m = backtest_market(_candles([100.0] * 10), min_confidence=0.5)
    assert m["trades"] == 0 and m["return_pct"] == 0.0


def test_slowtrend_exit_on_signal_closes_on_regime_flip():
    """Slowtrend (no stop) enters above the long EMA and exits when price flips below it."""
    closes = [100.0 + i for i in range(60)] + [
        160.0 - 2 * i for i in range(40)
    ]  # rise, then fall through EMA
    m = backtest_market(
        _candles(closes),
        params={"mode": "slowtrend"},
        exit_on_signal=True,
        min_confidence=0.0,
        fee_pct=0.0,
    )
    assert m["trades"] >= 1
