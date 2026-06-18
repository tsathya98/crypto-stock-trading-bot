"""Tests for app/engine/crypto_trader.py — the guarded order execution path."""

from unittest.mock import AsyncMock

import pytest

from app.engine import crypto_book, crypto_trader
from app.engine.coindcx import CoinDCXError


class _FakeClient:
    """Stand-in CoinDCX client for execute_order."""

    def __init__(self):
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


@pytest.fixture
def fake(monkeypatch, tmp_path):
    """A fake client wired to a temp order log + paper book, dry-run on, cap 500."""
    monkeypatch.setattr(crypto_trader, "ORDER_LOG", tmp_path / "orders.json")
    monkeypatch.setattr(crypto_trader, "_markets", {})  # reset module cache
    monkeypatch.setattr(crypto_trader.settings, "crypto_dry_run", True)
    monkeypatch.setattr(crypto_trader.settings, "crypto_max_order_value", 500.0)
    monkeypatch.setattr(crypto_book, "POSITIONS_PATH", tmp_path / "positions.json")
    monkeypatch.setattr(crypto_book, "EQUITY_PATH", tmp_path / "equity.json")
    monkeypatch.setattr(crypto_book, "MARKS_PATH", tmp_path / "marks.json")
    monkeypatch.setattr(crypto_book.settings, "crypto_paper_cash", 1000.0)
    monkeypatch.setattr(crypto_book.settings, "crypto_fee_pct", 0.0)
    return _FakeClient()


async def test_dry_run_simulates(fake):
    """Dry-run logs a simulated fill, records the position, never calls live."""
    out = await crypto_trader.execute_order(fake, "BTCINR", "buy", 1.0)
    assert out["status"] == "simulated" and out["order"] is None
    assert out["position"]["action"] == "buy"
    fake.place_order.assert_not_called()


async def test_cap_blocks_entry(monkeypatch, fake):
    """An entry valued above the cap is rejected before any live call."""
    monkeypatch.setattr(crypto_trader.settings, "crypto_max_order_value", 50.0)
    with pytest.raises(CoinDCXError):
        await crypto_trader.execute_order(fake, "BTCINR", "buy", 1.0)  # 1*100 = 100 > 50


async def test_exit_bypasses_cap(monkeypatch, fake):
    """An is_exit sell is allowed through even above the cap (must flatten)."""
    await crypto_trader.execute_order(fake, "BTCINR", "buy", 2.0)  # hold 2 @ 100
    monkeypatch.setattr(crypto_trader.settings, "crypto_max_order_value", 50.0)
    out = await crypto_trader.execute_order(
        fake, "BTCINR", "sell", 2.0, is_exit=True
    )  # 200 > 50, ok
    assert out["status"] == "simulated" and out["position"]["action"] == "sell"


@pytest.mark.parametrize(
    "side,qty,otype,price",
    [
        ("hold", 1.0, "market_order", 0.0),  # bad side
        ("buy", 0.0, "market_order", 0.0),  # non-positive qty
        ("buy", 1.0, "stop_order", 0.0),  # bad order type
        ("buy", 1.0, "limit_order", 0.0),  # limit without price
        ("buy", 0.00001, "market_order", 0.0),  # below min_quantity (0.0001)
    ],
)
async def test_rejects_bad_input(fake, side, qty, otype, price):
    """Input validation and the exchange minimum block before any live call."""
    with pytest.raises(CoinDCXError):
        await crypto_trader.execute_order(fake, "BTCINR", side, qty, otype, price)
    fake.place_order.assert_not_called()


async def test_live_places(monkeypatch, fake):
    """With dry-run off and within the cap, the live endpoint is called."""
    monkeypatch.setattr(crypto_trader.settings, "crypto_dry_run", False)
    out = await crypto_trader.execute_order(fake, "btcinr", "buy", 1.0)  # lowercase normalised
    assert out["status"] == "placed"
    fake.place_order.assert_awaited_once()


async def test_quantises_to_step(fake):
    """A raw quantity is rounded to the market's lot step before the order is sized."""
    fake.markets = AsyncMock(
        return_value=[
            {
                "coindcx_name": "BTCINR",
                "pair": "I-BTC_INR",
                "min_quantity": 1e-05,
                "min_notional": 0,
                "step": 1e-05,
                "target_currency_precision": 5,
            },
        ]
    )
    out = await crypto_trader.execute_order(
        fake, "BTCINR", "buy", 0.000018837
    )  # → nearest step 2e-05
    assert out["quantity"] == 2e-05
