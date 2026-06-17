"""Tests for app/reco/quant.py and the quant branch of the reco engine."""

import pandas as pd
import pytest

import app.reco.engine as engine
import app.reco.quant as quant
from app.data.store import save_candles


def _daily_df(closes: list[float]) -> pd.DataFrame:
    idx = pd.date_range(end=pd.Timestamp.now(tz="Asia/Kolkata").normalize(),
                        periods=len(closes), freq="D")
    base = pd.Series(closes, index=idx, dtype=float)
    return pd.DataFrame({"open": base, "high": base + 1, "low": base - 1,
                         "close": base, "volume": 1000.0}, index=idx)


def test_score_closes_bullish_on_persistent_uptrend():
    closes = [100 * 1.004**i for i in range(300)]
    out = quant.score_closes(closes)
    assert out["label"] == "Bullish" and out["score"] > 15
    assert out["components"]["above_200dma"] is True
    assert out["components"]["pct_off_52w_high"] < 1.0


def test_score_closes_bearish_on_persistent_downtrend():
    closes = [100 * 0.997**i for i in range(300)]
    out = quant.score_closes(closes)
    assert out["label"] == "Bearish" and out["score"] < -15
    assert out["components"]["above_200dma"] is False


def test_score_closes_needs_history():
    out = quant.score_closes([100.0] * 50)
    assert out["label"] == "No data" and out["score"] == 0


async def test_quant_score_reads_stored_daily_candles(tmp_store, monkeypatch):
    closes = [100 * 1.004**i for i in range(300)]
    save_candles("RELIANCE", "1d", _daily_df(closes))

    async def no_fetch(symbols, interval, days):
        return {}

    monkeypatch.setattr(quant, "fetch_history", no_fetch)
    out = await quant.quant_score("RELIANCE")
    assert out["label"] == "Bullish"


async def test_daily_history_backfills_on_miss(tmp_store, monkeypatch):
    fetched_for = []

    async def fake_fetch(symbols, interval, days):
        fetched_for.extend(symbols)
        return {"INFY": _daily_df([100.0 + i for i in range(250)])}

    monkeypatch.setattr(quant, "fetch_history", fake_fetch)
    df = await quant.daily_history("INFY")
    assert fetched_for == ["INFY"] and len(df) == 250


def _row(symbol, delivery=0, intraday=0, close=100.0, atr=2.0):
    return {"symbol": symbol, "name": symbol, "close": close, "atr": atr,
            "delivery_score": delivery, "delivery_detail": "6m +30%",
            "intraday_score": intraday, "intraday_detail": "5d +4%"}


async def test_generate_recommendations_quant_mode(monkeypatch):
    """Quant mode emits priced, sized intraday + delivery ideas, news/AI off."""

    async def fake_scan(refresh=False):
        return [
            _row("INFY", delivery=60),                 # delivery pick
            _row("TATASTEEL", delivery=10, intraday=45),  # intraday pick
            _row("WEAK", delivery=5, intraday=5),      # below threshold
        ]

    async def boom(force=False):  # news must never be fetched in quant mode
        raise AssertionError("fetch_news called in quant mode")

    async def fake_quote(symbol):
        return {"ltp": 139.5, "prev_close": 138.0}

    monkeypatch.setattr(engine, "scan_all", fake_scan)
    monkeypatch.setattr(engine, "quote_one", fake_quote)
    monkeypatch.setattr(engine, "fetch_news", boom)
    monkeypatch.setattr(engine, "decisions", lambda: {})
    monkeypatch.setattr(engine, "get_runtime",
                        lambda: {"max_investment": 1_000_000, "reco_mode": "quant"})

    recos = await engine.generate_recommendations()

    assert {r["symbol"] for r in recos} == {"INFY", "TATASTEEL"}
    infy = next(r for r in recos if r["symbol"] == "INFY")
    tata = next(r for r in recos if r["symbol"] == "TATASTEEL")
    assert infy["horizon"] == "DELIVERY" and tata["horizon"] == "INTRADAY"
    assert infy["side"] == "BUY" and infy["qty"] > 0
    assert infy["signals"]["news"]["label"] == "Quant mode"
    assert infy["target"] > infy["price"] > infy["stop"]
    # delivery stop is wider than intraday stop (2x vs 1x ATR)
    assert (infy["price"] - infy["stop"]) > (tata["price"] - tata["stop"])


async def test_quant_mode_skips_weak_scores(monkeypatch):
    async def fake_scan(refresh=False):
        return [_row("WEAK", delivery=5, intraday=5)]

    monkeypatch.setattr(engine, "scan_all", fake_scan)
    monkeypatch.setattr(engine, "decisions", lambda: {})
    monkeypatch.setattr(engine, "get_runtime",
                        lambda: {"max_investment": 1_000, "reco_mode": "quant"})

    assert await engine.generate_recommendations() == []


def test_intraday_score_directions():
    up = [100 + i * 0.8 for i in range(60)]
    down = [200 - i * 0.8 for i in range(60)]
    s_up, _ = quant.intraday_score(up)
    s_down, _ = quant.intraday_score(down)
    assert s_up > 15 and s_down < -15
