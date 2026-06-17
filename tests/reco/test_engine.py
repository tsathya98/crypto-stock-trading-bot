"""Tests for app/reco/engine.py — scoring, fusion, sizing, and generation."""

from datetime import datetime, timezone

import pandas as pd
import pytest

import app.reco.engine as engine
from app.data.store import save_candles


@pytest.mark.parametrize("value,expected", [(-5, -1.0), (0.5, 0.5), (5, 1.0)])
def test_clamp(value, expected):
    """_clamp bounds values into [-1, 1]."""
    assert engine._clamp(value) == expected


@pytest.mark.parametrize(
    "tech,news_score,news_label,exp_conflict",
    [
        (50, 40, "Bullish", False),    # agreement
        (50, -40, "Bearish", True),    # conflict
        (50, 0, "No news", False),     # technical-only
    ],
)
def test_fuse_agreement_and_conflict(tech, news_score, news_label, exp_conflict):
    """Agreement lifts confidence; opposing signals are flagged conflicting."""
    technical = {"score": tech, "label": "Bullish", "detail": ""}
    news = {"score": news_score, "label": news_label, "detail": ""}

    score, confidence, conflicting = engine._fuse(technical, news)

    assert conflicting is exp_conflict
    assert 0.2 <= confidence <= 0.97
    if news_label == "No news":
        assert score == tech  # news contributes nothing when absent


def test_news_signal_aggregates_recent_hits():
    """Recent stories on a symbol drive a signed sentiment score."""
    now = datetime.now(timezone.utc).isoformat()
    items = [
        {"symbols": ["INFY"], "sentiment": 3, "foreign": False, "published": now,
         "title": "Infosys wins big order", "source": "ET", "link": "x"},
        {"symbols": ["INFY"], "sentiment": 1, "foreign": False, "published": now,
         "title": "Infosys upgraded", "source": "MC", "link": "y"},
        {"symbols": ["TCS"], "sentiment": -2, "foreign": False, "published": now,
         "title": "ignored", "source": "z", "link": "z"},
    ]

    out = engine._news_signal("INFY", items)

    assert out["score"] > 0 and out["label"] == "Bullish"
    assert "Infosys" in out["headline"]


def test_news_signal_no_hits():
    """A symbol with no recent stories returns a neutral 'No news' signal."""
    out = engine._news_signal("INFY", [])
    assert out["score"] == 0 and out["label"] == "No news"


@pytest.mark.parametrize(
    "price,stop_dist,limit,expected",
    [
        (1000.0, 20.0, 1_000_000.0, 50),  # risk-bound: capital*1%/20
        (1000.0, 20.0, 100.0, 0),         # hard limit blocks even one share
    ],
)
def test_size_respects_risk_and_limit(price, stop_dist, limit, expected):
    """Quantity is the smaller of the risk size and the hard-limit cap."""
    assert engine._size(price, stop_dist, limit) == expected


def test_technical_reads_uptrend_as_bullish(tmp_store):
    """A steady uptrend scores positive with EMA9>EMA21 and high RSI."""
    idx = pd.date_range("2026-06-05 09:15", periods=40, freq="5min", tz="Asia/Kolkata")
    base = pd.Series([100 + i for i in range(40)], index=idx, dtype=float)
    df = pd.DataFrame({"open": base, "high": base + 1, "low": base - 1,
                       "close": base + 0.5, "volume": 1000.0}, index=idx)
    save_candles("INFY", "5m", df)

    out = engine._technical("INFY")

    assert out["score"] > 15 and out["label"] == "Bullish"


async def test_generate_recommendations_emits_priced_idea(tmp_store, monkeypatch):
    """A strong technical with a live price yields a sized, fused recommendation."""
    idx = pd.date_range("2026-06-05 09:15", periods=40, freq="5min", tz="Asia/Kolkata")
    base = pd.Series([100 + i for i in range(40)], index=idx, dtype=float)
    df = pd.DataFrame({"open": base, "high": base + 1, "low": base - 1,
                       "close": base + 0.5, "volume": 1000.0}, index=idx)
    save_candles("INFY", "5m", df)

    async def fake_news(force=False):
        return []

    monkeypatch.setattr(engine, "fetch_news", fake_news)
    monkeypatch.setattr(engine, "get_prices", lambda: {"INFY": {"price": 139.5, "live": True, "change_pct": 1.2}})
    monkeypatch.setattr(engine, "decisions", lambda: {})
    monkeypatch.setattr(engine, "get_runtime", lambda: {"max_investment": 1_000_000})

    recos = await engine.generate_recommendations()

    infy = next(r for r in recos if r["symbol"] == "INFY")
    assert infy["side"] == "BUY" and infy["qty"] > 0
    assert infy["target"] > infy["price"] > infy["stop"]
    assert infy["signals"]["technical"]["score"] > 0 and infy["live"] is True
