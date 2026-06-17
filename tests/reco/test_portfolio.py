"""Tests for app/reco/portfolio.py — decisions, exits, marking, scoreboard."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

import app.reco.portfolio as pf

IST = ZoneInfo("Asia/Kolkata")
RECO = {"id": "abc123", "symbol": "RELIANCE", "side": "BUY", "qty": 5,
        "price": 1000.0, "stop": 980.0, "target": 1030.0, "headline": "demo"}


class _FrozenDatetime:
    """datetime stand-in whose now() returns a fixed mid-session IST time."""

    @staticmethod
    def now(tz=None):
        return datetime(2026, 6, 5, 11, 0, tzinfo=tz)


@pytest.fixture(autouse=True)
def isolated_portfolio(tmp_path, monkeypatch):
    """Redirect persistence to a temp file and freeze time to mid-session."""
    monkeypatch.setattr(pf, "PORTFOLIO_PATH", tmp_path / "portfolio.json")
    monkeypatch.setattr(pf, "datetime", _FrozenDatetime)


def test_accept_then_decisions_reports_accepted():
    """Accepting opens a position and surfaces as an accepted decision."""
    result = pf.accept_reco(RECO)
    assert result["status"] == "accepted" and result["qty"] == 5
    assert pf.decisions()["abc123"]["status"] == "accepted"


def test_reject_records_rejection():
    """Rejecting records the decision without opening a position."""
    pf.reject_reco("xyz")
    assert pf.decisions()["xyz"] == {"status": "rejected", "qty": None, "decided_at": None}


@pytest.mark.parametrize(
    "side,price,expected",
    [
        ("BUY", 1031.0, "TARGET"),
        ("BUY", 979.0, "STOP_LOSS"),
        ("SELL", 969.0, "TARGET"),
        ("SELL", 1021.0, "STOP_LOSS"),
        ("BUY", 1005.0, None),  # mid-session, between stop and target -> stay open
    ],
)
def test_exit_reason(side, price, expected):
    """Exit triggers on target/stop; otherwise the position stays open."""
    pos = {"side": side, "stop": 980.0 if side == "BUY" else 1020.0,
           "target": 1030.0 if side == "BUY" else 970.0}
    assert pf._exit_reason(pos, price) == expected


def test_close_accounts_costs_and_r_multiple():
    """A profitable BUY exit books a positive net P&L and R multiple."""
    pos = {"id": "i", "symbol": "RELIANCE", "side": "BUY", "qty": 5,
           "entry_price": 1000.0, "stop": 980.0, "target": 1030.0,
           "entry_ts": "t", "headline": "h"}
    trade = pf._close(pos, 1030.0, "TARGET")
    assert trade["gross_pnl"] == 150.0  # (1030-1000)*5
    assert trade["net_pnl"] < trade["gross_pnl"]  # costs deducted
    assert trade["r_multiple"] == pytest.approx(1.5, abs=0.01)  # 30 / 20 stop


def test_scoreboard_summarises_closed_trades():
    """The scoreboard aggregates win rate, P&L, and exit-reason counts."""
    closed = [
        {"net_pnl": 100.0, "r_multiple": 1.5, "exit_reason": "TARGET"},
        {"net_pnl": -50.0, "r_multiple": -1.0, "exit_reason": "STOP_LOSS"},
    ]
    board = pf._scoreboard(closed)
    assert board["trades"] == 2 and board["wins"] == 1 and board["win_rate"] == 50.0
    assert board["net_pnl"] == 50.0 and board["by_reason"] == {"TARGET": 1, "STOP_LOSS": 1}


def test_scoreboard_empty():
    """An empty book reports zeroed stats."""
    assert pf._scoreboard([])["trades"] == 0


@pytest.mark.parametrize(
    "side,price",
    [("BUY", 5.0), ("BUY", 50_000.0), ("SELL", 5.0), ("SELL", 50_000.0)],
)
def test_exit_reason_ignores_zero_levels(side, price):
    """A manual position with no stop/target never exits on price (only square-off)."""
    pos = {"side": side, "stop": 0, "target": 0}
    # mid-session (frozen 11:00) so square-off does not fire either
    assert pf._exit_reason(pos, price) is None


def test_open_manual_opens_position_with_optional_levels():
    """A manual trade opens a position and shows up in the open book."""
    result = pf.open_manual("TATASTEEL", "BUY", 10, 197.65)
    assert result["status"] == "accepted" and result["qty"] == 10
    data = pf._load()
    pos = data["open"][result["id"]]
    assert pos["symbol"] == "TATASTEEL" and pos["stop"] == 0.0 and pos["target"] == 0.0
    assert pos["headline"] == "Manual trade"


def test_manual_buy_and_hold_survives_view_then_closes(monkeypatch):
    """A no-stop/target manual position is not liquidated on the next view."""
    res = pf.open_manual("TATASTEEL", "BUY", 10, 197.65)
    monkeypatch.setattr(pf, "get_prices", lambda: {"TATASTEEL": {"price": 200.0, "live": True}})
    view = pf.portfolio_view()
    assert len(view["open"]) == 1  # did NOT instantly close as TARGET
    assert view["open"][0]["unrealised_pnl"] == pytest.approx((200.0 - 197.65) * 10, abs=0.01)

    trade = pf.close_position(res["id"], 200.0)
    assert trade["exit_reason"] == "MANUAL"
    assert pf._load()["open"] == {}


def test_portfolio_view_marks_open_then_closes_on_target(monkeypatch):
    """A view marks an open position live, then exits it when target is hit."""
    pf.accept_reco(RECO)

    # First view: price between stop and target -> stays open, marked live.
    monkeypatch.setattr(pf, "get_prices", lambda: {"RELIANCE": {"price": 1010.0, "live": True}})
    view = pf.portfolio_view()
    assert len(view["open"]) == 1
    assert view["open"][0]["unrealised_pnl"] == 50.0  # (1010-1000)*5
    assert view["live_marks"] == 1

    # Second view: price hits target -> position closes, scoreboard updates.
    monkeypatch.setattr(pf, "get_prices", lambda: {"RELIANCE": {"price": 1030.0, "live": True}})
    view = pf.portfolio_view()
    assert view["open"] == [] and view["scoreboard"]["trades"] == 1
    assert view["closed"][0]["exit_reason"] == "TARGET"
