"""Tests for mcp_server.py — the signal analyzer and the guarded order tool."""

from unittest.mock import AsyncMock, MagicMock

import pytest

import mcp_server
from app.engine.coindcx import CoinDCXError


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
    assert mcp_server._analyze(_candles(closes))["side"] == expected


class _FakeClient:
    """Stand-in CoinDCX client for the place_order tool."""

    def __init__(self, *_a, **_k):
        self.ticker = AsyncMock(return_value={"last_price": "100"})
        self.place_order = AsyncMock(return_value={"orders": [{"id": "abc"}]})
        self.close = AsyncMock()


async def test_place_order_dry_run_simulates(monkeypatch, tmp_path):
    """Dry-run mode logs a simulated fill and never calls the live endpoint."""
    fake = _FakeClient()
    monkeypatch.setattr(mcp_server, "CoinDCXClient", lambda *a, **k: fake)
    monkeypatch.setattr(mcp_server, "ORDER_LOG", tmp_path / "orders.json")
    monkeypatch.setattr(mcp_server.settings, "crypto_dry_run", True)
    monkeypatch.setattr(mcp_server.settings, "crypto_max_order_value", 500.0)

    out = await mcp_server.place_order("BTCINR", "buy", 1.0)
    assert out["status"] == "simulated" and out["order"] is None
    fake.place_order.assert_not_called()


async def test_place_order_cap_blocks(monkeypatch, tmp_path):
    """An order valued above the cap is rejected before any live call."""
    fake = _FakeClient()
    monkeypatch.setattr(mcp_server, "CoinDCXClient", lambda *a, **k: fake)
    monkeypatch.setattr(mcp_server, "ORDER_LOG", tmp_path / "orders.json")
    monkeypatch.setattr(mcp_server.settings, "crypto_dry_run", False)
    monkeypatch.setattr(mcp_server.settings, "crypto_max_order_value", 50.0)

    with pytest.raises(CoinDCXError):
        await mcp_server.place_order("BTCINR", "buy", 1.0)  # 1 * 100 = 100 > 50
    fake.place_order.assert_not_called()


async def test_place_order_live_places(monkeypatch, tmp_path):
    """With dry-run off and within the cap, the live order endpoint is called."""
    fake = _FakeClient()
    monkeypatch.setattr(mcp_server, "CoinDCXClient", lambda *a, **k: fake)
    monkeypatch.setattr(mcp_server, "ORDER_LOG", tmp_path / "orders.json")
    monkeypatch.setattr(mcp_server.settings, "crypto_dry_run", False)
    monkeypatch.setattr(mcp_server.settings, "crypto_max_order_value", 500.0)

    out = await mcp_server.place_order("BTCINR", "buy", 1.0)
    assert out["status"] == "placed"
    fake.place_order.assert_awaited_once()
