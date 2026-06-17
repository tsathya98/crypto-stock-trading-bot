"""Tests for app/engine/live_broker.py — guardrails, dry-run, and live path.

InvestRight is fully mocked; no test ever touches the real API.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

import app.engine.live_broker as lb

IST = ZoneInfo("Asia/Kolkata")


class _FrozenDatetime:
    """datetime stand-in returning a fixed mid-session IST time (11:00 < cutoff)."""

    @staticmethod
    def now(tz=None):
        return datetime(2026, 6, 5, 11, 0, tzinfo=tz)


class _FakeClient:
    """Stand-in InvestRight client that records the order it was asked to place."""

    last_order: dict | None = None

    def __init__(self, access_token=""):
        pass

    async def place_order(self, **kwargs):
        _FakeClient.last_order = kwargs
        return "ORD123"

    async def close(self):
        pass


@pytest.fixture(autouse=True)
def wired(tmp_path, monkeypatch):
    """Enable live trading with all broker dependencies mocked and time frozen."""
    monkeypatch.setattr(lb, "AUDIT_PATH", tmp_path / "live_orders.json")
    monkeypatch.setattr(lb, "datetime", _FrozenDatetime)
    monkeypatch.setattr(lb, "is_market_open", lambda: True)
    monkeypatch.setattr(lb, "get_runtime", lambda: {"max_investment": 100_000.0})
    monkeypatch.setattr(lb, "load_access_token", lambda: "tok")
    monkeypatch.setattr(lb, "InvestRightClient", _FakeClient)

    async def fake_quote(symbol):
        return {"ltp": 1000.0, "prev_close": 990.0}

    async def fake_resolve(symbols):
        return {s: "2885" for s in symbols}

    monkeypatch.setattr(lb, "quote_one", fake_quote)
    monkeypatch.setattr(lb, "resolve_security_ids", fake_resolve)
    monkeypatch.setattr(lb.settings, "live_trading_enabled", True)
    monkeypatch.setattr(lb.settings, "live_trading_dry_run", True)
    _FakeClient.last_order = None


async def test_blocked_when_disabled(monkeypatch):
    """With live trading off, no order is even attempted."""
    monkeypatch.setattr(lb.settings, "live_trading_enabled", False)
    with pytest.raises(lb.LiveOrderError, match="disabled"):
        await lb.place_live_order("RELIANCE", "BUY", 1, confirm=True)


async def test_requires_confirm():
    """An order without explicit confirm is refused."""
    with pytest.raises(lb.LiveOrderError, match="confirm"):
        await lb.place_live_order("RELIANCE", "BUY", 1, confirm=False)


async def test_rejects_bad_side_and_qty():
    """Side must be BUY/SELL and qty at least 1."""
    with pytest.raises(lb.LiveOrderError, match="side"):
        await lb.place_live_order("RELIANCE", "HOLD", 1, confirm=True)
    with pytest.raises(lb.LiveOrderError, match="qty"):
        await lb.place_live_order("RELIANCE", "BUY", 0, confirm=True)


async def test_blocks_over_hard_limit(monkeypatch):
    """Notional above the investment hard limit is blocked."""
    monkeypatch.setattr(lb, "get_runtime", lambda: {"max_investment": 500.0})
    with pytest.raises(lb.LiveOrderError, match="hard limit"):
        await lb.place_live_order("RELIANCE", "BUY", 1, confirm=True)  # 1000 > 500


async def test_dry_run_rehearses_without_sending():
    """Dry-run resolves id + token and audits, but never calls place_order."""
    result = await lb.place_live_order("RELIANCE", "BUY", 2, confirm=True)
    assert result["dry_run"] is True and result["status"] == "dry_run"
    assert result["order_id"] is None
    assert result["security_id"] == "2885"  # resolution genuinely ran
    assert _FakeClient.last_order is None  # the POST was short-circuited
    assert lb.AUDIT_PATH.exists()  # the attempt was logged


async def test_live_path_places_and_audits(monkeypatch):
    """With dry-run off, the order is sent and recorded as placed."""
    monkeypatch.setattr(lb.settings, "live_trading_dry_run", False)
    result = await lb.place_live_order("RELIANCE", "SELL", 3, confirm=True)
    assert result["status"] == "placed" and result["order_id"] == "ORD123"
    assert _FakeClient.last_order["transaction_type"] == "Sell"
    assert _FakeClient.last_order["quantity"] == 3
    assert _FakeClient.last_order["product"] == "INTRADAY"


def test_live_status_reflects_settings(monkeypatch):
    """live_status surfaces the current posture for the dashboard."""
    monkeypatch.setattr(lb.settings, "live_trading_enabled", True)
    monkeypatch.setattr(lb.settings, "live_trading_dry_run", False)
    status = lb.live_status()
    assert status["enabled"] is True and status["dry_run"] is False
    assert "token_present" in status and "market_open" in status


def test_marketable_limit_tick_aligned():
    """BUY nudges up, SELL nudges down, both on the 0.05 tick."""
    buy = lb._marketable_limit(1000.0, "BUY")
    sell = lb._marketable_limit(1000.0, "SELL")
    assert buy >= 1002.5 and sell <= 997.5  # 0.25% buffer
    assert round(buy % 0.05, 6) in (0.0, 0.05) and round(sell % 0.05, 6) in (0.0, 0.05)


async def test_live_order_goes_as_limit(monkeypatch):
    """The broker receives a LIMIT order priced at the marketable limit."""
    monkeypatch.setattr(lb.settings, "live_trading_dry_run", False)
    record = await lb.place_live_order("RELIANCE", "BUY", 1, confirm=True)
    sent = _FakeClient.last_order
    assert sent["order_type"] == "LIMIT"
    assert sent["price"] == record["limit_price"] > 1000.0
    assert sent["product"] == "INTRADAY"


async def test_delivery_product_passes_through_and_skips_cutoff(monkeypatch):
    """DELIVERY orders work after the 15:00 intraday cutoff."""
    class _LateDatetime:
        @staticmethod
        def now(tz=None):
            return datetime(2026, 6, 5, 15, 10, tzinfo=tz)

    monkeypatch.setattr(lb, "datetime", _LateDatetime)
    monkeypatch.setattr(lb.settings, "live_trading_dry_run", False)
    with pytest.raises(lb.LiveOrderError, match="INTRADAY"):
        await lb.place_live_order("RELIANCE", "BUY", 1, confirm=True, product="INTRADAY")
    record = await lb.place_live_order("RELIANCE", "BUY", 1, confirm=True, product="DELIVERY")
    assert record["product"] == "DELIVERY"
    assert _FakeClient.last_order["product"] == "DELIVERY"


async def test_invalid_product_rejected():
    with pytest.raises(lb.LiveOrderError, match="product"):
        await lb.place_live_order("RELIANCE", "BUY", 1, confirm=True, product="MTF")
