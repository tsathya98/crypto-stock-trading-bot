"""Tests for mcp_server.py — the thin MCP tool wrappers over the shared engine."""

from unittest.mock import AsyncMock

import mcp_server
from app.engine import crypto_book, crypto_trader


class _FakeClient:
    """Stand-in CoinDCX client for the MCP tools."""

    def __init__(self, *_a, **_k):
        self.ticker = AsyncMock(return_value={"last_price": "100"})
        self.place_order = AsyncMock(return_value={"orders": [{"id": "abc"}]})
        self.markets = AsyncMock(
            return_value=[
                {
                    "coindcx_name": "BTCINR",
                    "pair": "I-BTC_INR",
                    "min_quantity": 0.0001,
                    "min_notional": 10,
                },
            ]
        )
        self.close = AsyncMock()


def _wire(monkeypatch, tmp_path):
    """Point the tools at a fake client + temp log/book, dry-run on."""
    monkeypatch.setattr(mcp_server, "CoinDCXClient", _FakeClient)
    monkeypatch.setattr(crypto_trader, "ORDER_LOG", tmp_path / "orders.json")
    monkeypatch.setattr(crypto_trader, "_markets", {})
    monkeypatch.setattr(crypto_trader.settings, "crypto_dry_run", True)
    monkeypatch.setattr(crypto_book, "POSITIONS_PATH", tmp_path / "positions.json")
    monkeypatch.setattr(crypto_book, "EQUITY_PATH", tmp_path / "equity.json")
    monkeypatch.setattr(crypto_book, "MARKS_PATH", tmp_path / "marks.json")
    monkeypatch.setattr(crypto_book.settings, "crypto_paper_cash", 1000.0)
    monkeypatch.setattr(crypto_book.settings, "crypto_fee_pct", 0.0)


async def test_place_order_delegates_dry_run(monkeypatch, tmp_path):
    """place_order routes through the guarded path and simulates the fill."""
    _wire(monkeypatch, tmp_path)
    out = await mcp_server.place_order("BTCINR", "buy", 1.0)
    assert out["status"] == "simulated" and out["position"]["action"] == "buy"


async def test_get_positions_returns_book_view(monkeypatch, tmp_path):
    """get_positions marks the open book and returns equity/PnL."""
    _wire(monkeypatch, tmp_path)
    await mcp_server.place_order("BTCINR", "buy", 1.0)  # opens 1 @ 100, cash 900
    view = await mcp_server.get_positions()
    assert view["equity"] == 1000.0 and view["open"][0]["market"] == "BTCINR"
