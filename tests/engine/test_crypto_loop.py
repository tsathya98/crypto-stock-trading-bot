"""Tests for app/engine/crypto_loop.py — the autonomous deterministic loop tick."""

import time
from unittest.mock import AsyncMock

import pytest

from app.engine import crypto_book, crypto_loop, crypto_trader


class _FakeClient:
    """Configurable CoinDCX stand-in: fixed ticker price + candle series."""

    def __init__(self, price, closes=None):
        self.ticker = AsyncMock(return_value={"last_price": str(price)})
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
        candles = [
            {"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1}
            for c in (closes or [])
        ]
        self.candles = AsyncMock(return_value=candles)
        self.place_order = AsyncMock()
        self.close = AsyncMock()


class _HoldClient:
    """Stand-in for hold/DCA: all-markets ticker list (no arg) + single-market price."""

    def __init__(self, price=100.0):
        self._price = price
        self.markets = AsyncMock(
            return_value=[
                {"coindcx_name": "BTCINR", "pair": "I-BTC_INR"},
                {"coindcx_name": "ETHINR", "pair": "I-ETH_INR"},
                {"coindcx_name": "USDTINR", "pair": "I-USDT_INR"},
            ]
        )
        self.place_order = AsyncMock()
        self.close = AsyncMock()

    async def ticker(self, market=None):
        if market is None:  # liquid_markets ranks the whole universe by turnover
            return [
                {
                    "market": "USDTINR",
                    "volume": 999,
                    "last_price": 1.0,
                },  # most liquid but pegged → excluded
                {"market": "BTCINR", "volume": 100, "last_price": self._price},
                {"market": "ETHINR", "volume": 90, "last_price": self._price},
            ]
        return {"last_price": str(self._price)}


@pytest.fixture
def env(monkeypatch, tmp_path):
    """Isolate all state files and pin dry-run paper settings for the loop."""
    monkeypatch.setattr(crypto_loop, "STATE_PATH", tmp_path / "agent.json")
    monkeypatch.setattr(crypto_loop, "SIGNALS_PATH", tmp_path / "signals.json")
    monkeypatch.setattr(crypto_book, "POSITIONS_PATH", tmp_path / "positions.json")
    monkeypatch.setattr(crypto_book, "EQUITY_PATH", tmp_path / "equity.json")
    monkeypatch.setattr(crypto_book, "MARKS_PATH", tmp_path / "marks.json")
    monkeypatch.setattr(crypto_trader, "ORDER_LOG", tmp_path / "orders.json")
    monkeypatch.setattr(crypto_trader, "_markets", {})
    for mod in (crypto_loop.settings, crypto_book.settings, crypto_trader.settings):
        monkeypatch.setattr(mod, "crypto_dry_run", True)
        monkeypatch.setattr(mod, "crypto_paper_cash", 1000.0)
        monkeypatch.setattr(mod, "crypto_fee_pct", 0.0)
        monkeypatch.setattr(mod, "crypto_max_order_value", 500.0)
        monkeypatch.setattr(mod, "crypto_min_confidence", 0.5)
        monkeypatch.setattr(mod, "crypto_max_positions", 1)
        monkeypatch.setattr(mod, "crypto_atr_trail_mult", 3.0)
        monkeypatch.setattr(mod, "crypto_max_drawdown_pct", 10.0)
        monkeypatch.setattr(mod, "crypto_candle_interval", "5m")
        monkeypatch.setattr(
            mod, "crypto_scan_enabled", False
        )  # these tests exercise the watchlist path
        monkeypatch.setattr(
            mod, "crypto_strategy", "signal"
        )  # default is "hold"; most tests cover the signal path
        monkeypatch.setattr(
            mod, "crypto_hold_markets", ""
        )  # hold tests opt into scan vs fixed explicitly


async def test_tick_enters_on_buy_signal(env, monkeypatch):
    """A rising market yields a BUY → the loop opens a paper position with a plan."""
    monkeypatch.setattr(crypto_loop.settings, "crypto_watchlist", "BTCINR")
    client = _FakeClient(price=129.0, closes=[100.0 + i for i in range(60)])
    summary = await crypto_loop.tick(client)
    assert summary["open"] == ["BTCINR"]
    assert summary["actions"][0]["action"] == "enter"
    assert crypto_book.load_book()["open"]["BTCINR"]["qty"] > 0


async def test_tick_atr_trailing_exit(env, monkeypatch):
    """The ATR trailing stop ratchets up under the high-water mark and exits."""
    monkeypatch.setattr(crypto_loop.settings, "crypto_watchlist", "")  # no new entries
    crypto_book.record_fill("BTCINR", "buy", 1.0, 100.0)  # hold 1 @ 100
    # high-water 120, ATR 5, trail mult 3 → stop ratchets to 120 − 15 = 105
    crypto_loop._save_state(
        {
            "halted": False,
            "peak_equity": 1000.0,
            "plans": {"BTCINR": {"stop": 90.0, "atr": 5.0, "high_water": 120.0}},
            "log": [],
        }
    )
    client = _FakeClient(price=100.0)  # below the ratcheted 105 stop
    summary = await crypto_loop.tick(client)
    assert (
        summary["actions"][0]["action"] == "exit"
        and summary["actions"][0]["reason"] == "TRAIL_STOP"
    )
    assert "BTCINR" not in crypto_book.load_book()["open"]


async def test_tick_kill_switch_halts_and_flattens(env, monkeypatch):
    """Equity below the drawdown threshold halts the loop and flattens all."""
    monkeypatch.setattr(crypto_loop.settings, "crypto_watchlist", "")
    crypto_book.record_fill("BTCINR", "buy", 1.0, 100.0)  # cash 900, hold 1
    crypto_loop._save_state(
        {
            "halted": False,
            "peak_equity": 1200.0,  # equity ~1000 → -16% drawdown
            "plans": {"BTCINR": {"stop": 0.0, "target": 0.0}},
            "log": [],
        }
    )
    client = _FakeClient(price=100.0)
    summary = await crypto_loop.tick(client)
    assert summary["halted"] is True
    assert any(a["action"] == "halt" for a in summary["actions"])
    assert crypto_book.load_book()["open"] == {}


async def test_tick_trailing_stop_exit(env, monkeypatch):
    """Price falling back below a ratcheted trailing stop triggers a TRAIL_STOP."""
    monkeypatch.setattr(crypto_loop.settings, "crypto_watchlist", "")
    crypto_book.record_fill("BTCINR", "buy", 1.0, 100.0)
    crypto_loop._save_state(
        {
            "halted": False,
            "peak_equity": 1000.0,
            "plans": {"BTCINR": {"stop": 95.0, "target": 0.0}},
            "log": [],
        }
    )
    client = _FakeClient(
        price=90.0
    )  # below the prior 95 stop; new trail (87.3) is lower so 95 holds
    summary = await crypto_loop.tick(client)
    assert summary["actions"][0]["reason"] == "TRAIL_STOP"


async def test_tick_unpriced_open_stays(env, monkeypatch):
    """An open position with no live quote (price 0) is left untouched."""
    monkeypatch.setattr(crypto_loop.settings, "crypto_watchlist", "")
    crypto_book.record_fill("BTCINR", "buy", 1.0, 100.0)
    client = _FakeClient(price=0.0)
    await crypto_loop.tick(client)
    assert "BTCINR" in crypto_book.load_book()["open"]


async def test_tick_skips_flat_signal(env, monkeypatch):
    """A FLAT (no-conviction) market is not entered."""
    monkeypatch.setattr(crypto_loop.settings, "crypto_watchlist", "BTCINR")
    client = _FakeClient(price=100.0, closes=[100.0] * 60)  # flat → FLAT
    summary = await crypto_loop.tick(client)
    assert summary["open"] == [] and not any(a["action"] == "enter" for a in summary["actions"])


async def test_tick_skips_already_open_then_enters_next(env, monkeypatch):
    """An already-held watchlist market is skipped; a free slot fills the next."""
    monkeypatch.setattr(crypto_loop.settings, "crypto_watchlist", "BTCINR,ETHINR")
    monkeypatch.setattr(crypto_loop.settings, "crypto_max_positions", 2)
    crypto_book.record_fill("BTCINR", "buy", 1.0, 100.0)  # already open
    client = _FakeClient(price=129.0, closes=[100.0 + i for i in range(60)])
    client.markets.return_value.append(
        {"coindcx_name": "ETHINR", "pair": "I-ETH_INR", "min_quantity": 0.0001, "min_notional": 10}
    )
    summary = await crypto_loop.tick(client)
    assert "ETHINR" in summary["open"] and "BTCINR" in summary["open"]


async def test_tick_skips_when_order_rejected(env, monkeypatch):
    """A BUY whose order fails a guard (min notional) is logged as a skip."""
    monkeypatch.setattr(crypto_loop.settings, "crypto_watchlist", "BTCINR")
    client = _FakeClient(price=129.0, closes=[100.0 + i for i in range(60)])
    client.markets.return_value[0]["min_notional"] = 100000  # far above the ~485 budget
    summary = await crypto_loop.tick(client)
    assert summary["actions"][0]["action"] == "skip" and summary["open"] == []


async def test_tick_hold_dca_buys_top_nonpegged_basket(env, monkeypatch):
    """Hold/DCA buys the top non-pegged large-caps and holds; pegged USDT is skipped."""
    monkeypatch.setattr(crypto_loop.settings, "crypto_strategy", "hold")
    monkeypatch.setattr(crypto_loop.settings, "crypto_dca_basket_n", 2)
    monkeypatch.setattr(crypto_loop.settings, "crypto_dca_amount", 200.0)
    summary = await crypto_loop.tick(_HoldClient(price=100.0))
    bought = {a["market"] for a in summary["actions"] if a["action"] == "dca_buy"}
    assert bought == {"BTCINR", "ETHINR"}  # USDTINR is pegged → excluded
    assert summary["halted"] is False and "USDTINR" not in crypto_book.load_book()["open"]


async def test_tick_hold_fixed_basket_overrides_scan(env, monkeypatch):
    """A fixed crypto_hold_markets list is bought verbatim (the trusted big coins, no scan)."""
    monkeypatch.setattr(crypto_loop.settings, "crypto_strategy", "hold")
    monkeypatch.setattr(crypto_loop.settings, "crypto_hold_markets", "BTCINR,ETHINR")
    summary = await crypto_loop.tick(_HoldClient(price=100.0))
    bought = {a["market"] for a in summary["actions"] if a["action"] == "dca_buy"}
    assert bought == {"BTCINR", "ETHINR"}


async def test_tick_hold_skips_when_not_due(env, monkeypatch):
    """A DCA round that ran recently isn't repeated until the cadence elapses."""
    monkeypatch.setattr(crypto_loop.settings, "crypto_strategy", "hold")
    crypto_loop._save_state(
        {
            "halted": False,
            "peak_equity": 1000.0,
            "plans": {},
            "log": [],
            "last_dca_ts": int(time.time() * 1000),
        }
    )
    summary = await crypto_loop.tick(_HoldClient(price=100.0))
    assert not any(a["action"] == "dca_buy" for a in summary["actions"])


class _Stop(BaseException):
    """Sentinel raised from a patched sleep to break the otherwise-infinite loop."""


async def test_run_loop_runs_a_tick_then_sleeps(env, monkeypatch):
    """run_loop executes a tick and then sleeps the configured interval."""
    monkeypatch.setattr(crypto_loop.settings, "crypto_watchlist", "")
    monkeypatch.setattr(crypto_loop, "CoinDCXClient", lambda *a, **k: _FakeClient(price=100.0))

    async def stop(_):
        raise _Stop()

    monkeypatch.setattr(crypto_loop.asyncio, "sleep", stop)
    with pytest.raises(_Stop):
        await crypto_loop.run_loop()


async def test_run_loop_survives_a_tick_error(env, monkeypatch):
    """A failing tick is caught and the loop proceeds to sleep, not crash."""
    monkeypatch.setattr(crypto_loop, "CoinDCXClient", lambda *a, **k: _FakeClient(price=100.0))

    async def bad_tick(_):
        raise RuntimeError("network blip")

    async def stop(_):
        raise _Stop()

    monkeypatch.setattr(crypto_loop, "tick", bad_tick)
    monkeypatch.setattr(crypto_loop.asyncio, "sleep", stop)
    with pytest.raises(_Stop):
        await crypto_loop.run_loop()
