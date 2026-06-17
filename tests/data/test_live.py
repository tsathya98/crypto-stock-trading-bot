"""Tests for app/data/live.py — market hours, price cache, DELAYED fallback."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

import app.data.live as live
from app.data.store import save_candles

IST = ZoneInfo("Asia/Kolkata")


def test_is_market_open_session_bounds():
    """Open mid-session on a weekday; closed before open, after close, weekends."""
    assert live.is_market_open(datetime(2026, 6, 5, 11, 0, tzinfo=IST))  # Friday
    assert not live.is_market_open(datetime(2026, 6, 5, 9, 0, tzinfo=IST))
    assert not live.is_market_open(datetime(2026, 6, 5, 15, 45, tzinfo=IST))
    assert not live.is_market_open(datetime(2026, 6, 6, 11, 0, tzinfo=IST))  # Saturday


def test_get_prices_serves_fresh_quotes(monkeypatch):
    """A fresh cache entry is returned tagged live=True with its change_pct."""
    import time
    monkeypatch.setattr(live, "_live", {
        "RELIANCE": {"price": 1500.0, "change_pct": 1.1, "ts": time.time()},
    })
    monkeypatch.setattr(live, "last_close", lambda symbol: None)
    prices = live.get_prices()
    assert prices["RELIANCE"] == {"price": 1500.0, "live": True, "change_pct": 1.1}


def test_get_prices_falls_back_to_stored_close(tmp_store, monkeypatch):
    """With no live quote, the last stored close is served tagged DELAYED."""
    monkeypatch.setattr(live, "_live", {})
    idx = pd.date_range("2026-06-05 09:15", periods=3, freq="5min", tz="Asia/Kolkata")
    save_candles("INFY", "5m", pd.DataFrame(
        {"open": 100.0, "high": 101.0, "low": 99.0, "close": 140.0, "volume": 1.0}, index=idx,
    ))
    prices = live.get_prices()
    assert prices["INFY"] == {"price": 140.0, "live": False, "change_pct": None}
    assert "RELIANCE" not in prices  # nothing stored, nothing served


def test_feed_status_shape():
    """Status carries the keys the dashboard's FeedStatus type expects."""
    status = live.feed_status()
    for key in ("running", "live", "market_open", "last_poll", "error", "source"):
        assert key in status


async def test_resolve_security_ids_matches_master(monkeypatch):
    """Symbols resolve via the security master; misses are omitted."""
    master = pd.DataFrame({
        "SYMBOL": ["RELIANCE", "INFY"],
        "SECURITY_ID": ["2885", "1594"],
        "EXCHANGE": ["NSE", "NSE"],
    })

    class _FakeClient:
        def __init__(self, token):
            pass

        async def security_master(self):
            return master

        async def close(self):
            pass

    import app.engine.investright as ir
    monkeypatch.setattr(ir, "InvestRightClient", _FakeClient)
    monkeypatch.setattr(ir, "load_access_token", lambda: "tok")
    out = await live.resolve_security_ids(["RELIANCE", "NOSUCH"])
    assert out == {"RELIANCE": "2885"}


def test_resolve_from_master_picks_nse_equity_row():
    """Picks the NSE cash-EQ row, never an F&O row sharing the symbol."""
    master = pd.DataFrame({
        "TRADING_SYMBOL": ["M&M", "M&M", "M&M", "RELIANCE"],
        "SECURITY_ID": ["EQ-MM", "FUT-MM", "BSE-MM", "EQ-RELI"],
        "EXCHANGE": ["NSE", "NSE", "BSE", "NSE"],
        "SERIES": ["EQ", "FUTSTK", "EQ", "EQ"],
    })
    out = live.resolve_from_master(master, ["M&M", "RELIANCE"])
    assert out == {"M&M": "EQ-MM", "RELIANCE": "EQ-RELI"}


def test_resolve_from_master_tolerates_header_naming():
    """Spaces/case/underscores in headers and a squashed M&M still resolve."""
    master = pd.DataFrame({
        "Exchange Segment": ["nse_cm", "nse_cm"],
        "Security Id": ["111", "222"],
        "Trading Symbol": ["MM", "TCS"],  # stored without the ampersand
        "Instrument": ["EQUITY", "EQUITY"],
    })
    out = live.resolve_from_master(master, ["M&M", "TCS"])
    assert out == {"M&M": "111", "TCS": "222"}


def test_resolve_from_master_reports_unknown_columns(caplog):
    """When neither symbol nor id columns are found, returns {} and logs."""
    master = pd.DataFrame({"foo": [1], "bar": [2]})
    assert live.resolve_from_master(master, ["RELIANCE"]) == {}


def _real_schema_master() -> pd.DataFrame:
    """A few rows in the REAL InvestRight security-master schema."""
    cols = ["EXCHANGE", "SECURITY_ID", "INSTRUMENT_SEGMENT", "EXCH_SECURITY_ID",
            "SYMBOL_NAME", "UNDERLINE_SYMBOL"]
    rows = [
        ["NSE", "RELINDEQNR", "EQUITY", "2885", "RELIANCE", ""],
        ["NSE", "MAHMAHEQNR", "EQUITY", "2031", "M&M", ""],
        ["NSE", "116994", "OPTSTK", "116994", "M&M", "MAHMAHEQNR"],  # decoy option row
        ["NSE", "FUTMM", "FUTSTK", "9999", "M&M", "MAHMAHEQNR"],     # decoy future row
    ]
    return pd.DataFrame(rows, columns=cols)


def test_resolve_real_schema_orders_pick_alphanumeric_equity_id():
    """Order ids: the alphanumeric EQUITY security_id, never the option/future."""
    out = live.resolve_from_master(_real_schema_master(), ["M&M", "RELIANCE"])
    assert out == {"M&M": "MAHMAHEQNR", "RELIANCE": "RELINDEQNR"}


def test_resolve_real_schema_ltp_picks_numeric_token():
    """LTP: the numeric exch_security_id of the EQUITY row."""
    out = live.resolve_from_master(_real_schema_master(), ["M&M", "RELIANCE"], for_ltp=True)
    assert out == {"M&M": "2031", "RELIANCE": "2885"}
