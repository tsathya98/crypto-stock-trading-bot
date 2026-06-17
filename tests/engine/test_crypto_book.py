"""Tests for app/engine/crypto_book.py — the crypto paper position & PnL book."""

import pytest

from app.engine import crypto_book
from app.engine.coindcx import CoinDCXError


@pytest.fixture(autouse=True)
def _isolate_book(monkeypatch, tmp_path):
    """Point the book/equity files at a temp dir and fix cash/fee for math."""
    monkeypatch.setattr(crypto_book, "POSITIONS_PATH", tmp_path / "positions.json")
    monkeypatch.setattr(crypto_book, "EQUITY_PATH", tmp_path / "equity.json")
    monkeypatch.setattr(crypto_book, "MARKS_PATH", tmp_path / "marks.json")
    monkeypatch.setattr(crypto_book.settings, "crypto_paper_cash", 1000.0)
    monkeypatch.setattr(crypto_book.settings, "crypto_fee_pct", 0.0)


def test_buy_opens_and_averages_entry():
    """Two buys form one position at the quantity-weighted average entry."""
    crypto_book.record_fill("BTCINR", "buy", 1.0, 100.0)
    out = crypto_book.record_fill("BTCINR", "buy", 1.0, 200.0)
    book = crypto_book.load_book()
    assert out["avg_entry"] == 150.0
    assert book["open"]["BTCINR"]["qty"] == 2.0
    assert book["cash"] == 700.0  # 1000 - 100 - 200


def test_partial_sell_realises_pnl_and_keeps_remainder():
    """Selling part of a position banks net PnL and leaves the rest open."""
    crypto_book.record_fill("BTCINR", "buy", 2.0, 100.0)
    out = crypto_book.record_fill("BTCINR", "sell", 1.0, 150.0)
    book = crypto_book.load_book()
    assert out["net_pnl"] == 50.0
    assert book["realised_pnl"] == 50.0
    assert book["open"]["BTCINR"]["qty"] == 1.0
    assert book["cash"] == 950.0  # 1000 - 200 + 150


def test_full_sell_closes_position():
    """Selling the whole quantity moves it from open to the closed ledger."""
    crypto_book.record_fill("BTCINR", "buy", 1.0, 100.0)
    crypto_book.record_fill("BTCINR", "sell", 1.0, 120.0)
    book = crypto_book.load_book()
    assert "BTCINR" not in book["open"]
    assert len(book["closed"]) == 1 and book["closed"][0]["net_pnl"] == 20.0


def test_fee_nets_realised_pnl(monkeypatch):
    """A non-zero fee is charged on both legs and nets the realised PnL."""
    monkeypatch.setattr(crypto_book.settings, "crypto_fee_pct", 1.0)
    crypto_book.record_fill("BTCINR", "buy", 1.0, 100.0)   # entry fee 1.0
    out = crypto_book.record_fill("BTCINR", "sell", 1.0, 100.0)  # exit fee 1.0
    assert out["gross_pnl"] == 0.0 and out["net_pnl"] == -2.0


@pytest.mark.parametrize(
    "fills,exc_msg",
    [
        ([("BTCINR", "sell", 1.0, 100.0)], "no shorting"),          # sell with nothing held
        ([("BTCINR", "buy", 1.0, 100.0),
          ("BTCINR", "sell", 2.0, 100.0)], "no shorting"),          # sell more than held
        ([("BTCINR", "buy", 1.0, 2000.0)], "cash is free"),         # buy beyond cash
        ([("BTCINR", "buy", 0.0, 100.0)], "positive quantity"),     # bad fill
    ],
)
def test_record_fill_rejects(fills, exc_msg):
    """Long-only, cash, and positivity guards block bad fills."""
    with pytest.raises(CoinDCXError) as exc:
        for f in fills:
            crypto_book.record_fill(*f)
    assert exc_msg in str(exc.value)


def test_mark_values_equity_and_writes_curve():
    """Marking values open positions, computes equity, and appends a snapshot."""
    crypto_book.record_fill("BTCINR", "buy", 1.0, 100.0)  # cash 900, 1 BTC
    view = crypto_book.mark({"BTCINR": 150.0})
    assert view["unrealised_pnl"] == 50.0
    assert view["equity"] == 1050.0  # 900 cash + 1*150
    assert view["return_pct"] == 5.0
    assert view["open"][0]["priced"] is True
    assert crypto_book.EQUITY_PATH.exists()


def test_mark_falls_back_to_entry_when_unpriced():
    """A position with no live quote marks at entry and is flagged unpriced."""
    crypto_book.record_fill("BTCINR", "buy", 1.0, 100.0)
    view = crypto_book.mark({})
    assert view["open"][0]["priced"] is False
    assert view["unrealised_pnl"] == 0.0


def test_scoreboard_counts_wins_and_net():
    """The scoreboard aggregates closed trades into win rate and net PnL."""
    crypto_book.record_fill("BTCINR", "buy", 1.0, 100.0)
    crypto_book.record_fill("BTCINR", "sell", 1.0, 120.0)  # +20 win
    crypto_book.record_fill("ETHINR", "buy", 1.0, 100.0)
    crypto_book.record_fill("ETHINR", "sell", 1.0, 80.0)   # -20 loss
    board = crypto_book.mark({})["scoreboard"]
    assert board == {"trades": 2, "wins": 1, "win_rate": 50.0, "net_pnl": 0.0}
