"""Tests for app/api/main.py."""

import json

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import app.api.main as api

client = TestClient(api.app)

TRADES = pd.DataFrame(
    {
        "symbol": ["RELIANCE"], "side": ["BUY"], "qty": [10],
        "entry_price": [100.0], "exit_price": [102.0],
        "gross_pnl": [20.0], "costs": [5.0], "net_pnl": [15.0],
    }
)


@pytest.fixture
def api_dirs(tmp_path, monkeypatch):
    """Point the API at temp paper/backtest directories."""
    monkeypatch.setattr(api, "PAPER_DIR", tmp_path / "paper")
    monkeypatch.setattr(api, "BACKTESTS_DIR", tmp_path / "backtests")
    (tmp_path / "paper").mkdir()
    return tmp_path


def test_health_and_strategies():
    """Static endpoints respond with the universe and risk settings."""
    assert client.get("/health").json() == {"status": "ok"}
    body = client.get("/strategies").json()
    assert "RELIANCE" in body["instruments"]
    assert body["risk"]["square_off"] == "15:20"


def test_positions_404_then_ok(api_dirs):
    """Positions 404 before a session and serve state.json afterwards."""
    assert client.get("/positions").status_code == 404
    state = {"cash": 100000.0, "equity": 100000.0, "day_pnl": 0.0, "halted": False, "positions": []}
    (api_dirs / "paper" / "state.json").write_text(json.dumps(state))
    assert client.get("/positions").json()["cash"] == 100000.0


def test_trades_pnl_and_equity(api_dirs):
    """Ledger endpoints aggregate the persisted CSVs."""
    assert client.get("/trades").json() == []
    TRADES.to_csv(api_dirs / "paper" / "trades.csv", index=False)
    pd.DataFrame({"ts": ["2026-06-05T10:00:00"], "equity": [100015.0]}).to_csv(
        api_dirs / "paper" / "equity.csv", index=False
    )
    assert client.get("/trades").json()[0]["symbol"] == "RELIANCE"
    pnl = client.get("/pnl").json()
    assert pnl == {"trades": 1, "net_pnl": 15.0, "gross_pnl": 20.0, "costs": 5.0}
    assert client.get("/equity-curve").json()[0]["equity"] == 100015.0


def test_backtests_listing_and_details(api_dirs):
    """Backtest runs are listed with metrics; unknown run ids 404."""
    assert client.get("/backtests").json() == []
    run_dir = api_dirs / "backtests" / "20260605_100000"
    run_dir.mkdir(parents=True)
    (run_dir / "metrics.json").write_text(json.dumps({"trades": 1, "net_pnl": 15.0}))
    TRADES.to_csv(run_dir / "trades.csv", index=False)
    pd.DataFrame({"ts": ["2026-06-05T10:00:00"], "equity": [100015.0]}).to_csv(
        run_dir / "equity.csv", index=False
    )
    runs = client.get("/backtests").json()
    assert runs[0]["run_id"] == "20260605_100000"
    assert client.get("/backtests/20260605_100000/trades").json()[0]["net_pnl"] == 15.0
    assert client.get("/backtests/20260605_100000/equity").json()[0]["equity"] == 100015.0
    assert client.get("/backtests/nope/trades").status_code == 404
    assert client.get("/backtests/nope/equity").status_code == 404


def test_candles_intervals(tmp_store, monkeypatch):
    """/candles serves 5m, resamples 15m/1h, reads daily for 1d, 422s otherwise."""
    idx = pd.date_range("2026-06-05 09:15", periods=12, freq="5min", tz="Asia/Kolkata")
    base = pd.Series(range(100, 112), index=idx, dtype=float)
    five = pd.DataFrame({"open": base, "high": base + 1, "low": base - 1,
                         "close": base, "volume": 100.0}, index=idx)

    async def fake_ensure(symbol, interval="5m"):
        return five

    daily_idx = pd.date_range("2026-01-01", periods=30, freq="D", tz="Asia/Kolkata")
    daily = pd.DataFrame({"open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5,
                          "volume": 0.0}, index=daily_idx)

    async def fake_daily(symbol):
        return daily

    monkeypatch.setattr(api, "ensure_history", fake_ensure)
    monkeypatch.setattr(api, "daily_history", fake_daily)

    assert len(client.get("/candles/RELIANCE").json()) == 12
    out_15 = client.get("/candles/RELIANCE", params={"interval": "15m"}).json()
    assert len(out_15) == 4 and out_15[0]["close"] == 102.0
    out_1h = client.get("/candles/RELIANCE", params={"interval": "1h"}).json()
    assert len(out_1h) == 1 and out_1h[0]["volume"] == 1200.0
    assert len(client.get("/candles/RELIANCE", params={"interval": "1d"}).json()) == 30
    assert client.get("/candles/RELIANCE", params={"interval": "2h"}).status_code == 422


def test_search_returns_matches():
    """Search surfaces ticker matches for the autocomplete."""
    body = client.get("/search", params={"q": "rel"}).json()
    assert body[0]["symbol"] == "RELIANCE"


def test_quote_ok_and_404(monkeypatch):
    """A known ticker quotes; an unknown one 404s."""
    async def fake_quote(symbol):
        return {"ltp": 1000.0, "prev_close": 990.0} if symbol == "RELIANCE" else None

    monkeypatch.setattr(api, "quote_one", fake_quote)
    body = client.get("/quote/reliance").json()
    assert body == {"symbol": "RELIANCE", "price": 1000.0, "prev_close": 990.0,
                    "change_pct": 1.01, "live": body["live"]}
    assert client.get("/quote/bogus").status_code == 404


def test_trade_opens_and_enforces_limit(monkeypatch):
    """A manual trade opens within the limit and 422s when notional exceeds it."""
    async def fake_quote(symbol):
        return {"ltp": 1000.0, "prev_close": 990.0}

    monkeypatch.setattr(api, "quote_one", fake_quote)
    monkeypatch.setattr(api, "get_runtime", lambda: {"max_investment": 5_000.0})
    monkeypatch.setattr(api, "open_manual",
                        lambda *a, **k: {"status": "accepted", "id": "manual-x", "qty": a[2]})

    ok = client.post("/trade", json={"symbol": "tcs", "side": "BUY", "qty": 3})
    assert ok.json()["status"] == "accepted"
    over = client.post("/trade", json={"symbol": "tcs", "side": "BUY", "qty": 10})
    assert over.status_code == 422  # 10*1000 > 5000
    bad = client.post("/trade", json={"symbol": "tcs", "side": "HOLD", "qty": 1})
    assert bad.status_code == 422


def test_portfolio_close(monkeypatch):
    """Closing an open position routes to close_position; unknown id 404s."""
    monkeypatch.setattr(api, "portfolio_view",
                        lambda: {"open": [{"id": "manual-x", "last_price": 200.0, "entry_price": 197.0}]})
    monkeypatch.setattr(api, "close_position", lambda rid, price: {"id": rid, "exit_reason": "MANUAL"})
    assert client.post("/portfolio/manual-x/close").json()["exit_reason"] == "MANUAL"
    assert client.post("/portfolio/nope/close").status_code == 404


def test_live_order_disabled_by_default(monkeypatch):
    """Live order is 403 unless live trading is explicitly enabled."""
    monkeypatch.setattr(api.settings, "live_trading_enabled", False)
    resp = client.post("/live/order", json={"symbol": "RELIANCE", "side": "BUY", "qty": 1, "confirm": True})
    assert resp.status_code == 403


def test_live_order_enabled_routes_to_broker(monkeypatch):
    """When enabled, the request reaches the guarded broker."""
    monkeypatch.setattr(api.settings, "live_trading_enabled", True)

    async def fake_place(symbol, side, qty, confirm, product="INTRADAY"):
        return {"dry_run": True, "status": "dry_run", "symbol": symbol,
                "product": product, "order_id": None}

    monkeypatch.setattr(api, "place_live_order", fake_place)
    resp = client.post("/live/order", json={"symbol": "reliance", "side": "BUY", "qty": 1, "confirm": True})
    assert resp.json()["status"] == "dry_run" and resp.json()["symbol"] == "RELIANCE"


def test_live_status(monkeypatch):
    """Live status endpoint surfaces the posture dict."""
    monkeypatch.setattr(api, "live_status",
                        lambda: {"enabled": False, "dry_run": True, "token_present": False, "market_open": True})
    assert client.get("/live/status").json()["enabled"] is False


def test_settings_reco_mode_roundtrip(tmp_path, monkeypatch):
    """reco_mode is dashboard-editable and validated."""
    import app.config.runtime as runtime
    monkeypatch.setattr(runtime, "RUNTIME_PATH", tmp_path / "settings.json")
    assert client.get("/settings").json()["reco_mode"] == "agent"
    resp = client.post("/settings", json={"reco_mode": "quant"})
    assert resp.json()["reco_mode"] == "quant"
    assert client.post("/settings", json={"reco_mode": "vibes"}).status_code == 422


def test_discover_endpoint(monkeypatch):
    """/discover returns the ranked discovery payload."""

    async def fake_discover(limit, refresh):
        return {"generated_at": "2026-06-11T10:00:00+05:30", "source": "test",
                "items": [{"symbol": "TATASTEEL", "score": 42, "analyst": None}][:limit]}

    monkeypatch.setattr(api, "discover", fake_discover)
    body = client.get("/discover?limit=1").json()
    assert body["items"][0]["symbol"] == "TATASTEEL"


def test_trading_mode_live_blocks_paper_trade(monkeypatch):
    """In live trading mode the paper /trade endpoint is rejected."""
    monkeypatch.setattr(api, "get_runtime",
                        lambda: {"max_investment": 5_000.0, "trading_mode": "live"})
    resp = client.post("/trade", json={"symbol": "RELIANCE", "side": "BUY", "qty": 1})
    assert resp.status_code == 403 and "live" in resp.json()["detail"]


def test_trading_mode_live_blocks_reco_accept(monkeypatch):
    monkeypatch.setattr(api, "get_runtime",
                        lambda: {"max_investment": 5_000.0, "trading_mode": "live"})
    resp = client.post("/recommendations/abc123", json={"action": "accept", "qty": 1})
    assert resp.status_code == 403


def test_trading_mode_validated(tmp_path, monkeypatch):
    import app.config.runtime as runtime
    monkeypatch.setattr(runtime, "RUNTIME_PATH", tmp_path / "settings.json")
    assert client.post("/settings", json={"trading_mode": "yolo"}).status_code == 422
    assert client.post("/settings", json={"trading_mode": "live"}).json()["trading_mode"] == "live"


def test_broker_portfolio_no_token(monkeypatch):
    """Without a broker token the endpoint returns 401 with guidance."""
    from app.engine.investright import InvestRightError

    def no_token():
        raise InvestRightError("No access token - run scripts/ir_login.py first")

    monkeypatch.setattr(api, "load_access_token", no_token)
    resp = client.get("/broker/portfolio")
    assert resp.status_code == 401 and "ir_login" in resp.json()["detail"]


def test_broker_portfolio_happy_path(monkeypatch):
    monkeypatch.setattr(api, "load_access_token", lambda: "tok")

    class FakeClient:
        def __init__(self, token): pass
        async def holdings(self): return [{"isin": "INE", "quantity": 2}]
        async def positions(self): return []
        async def funds(self): return {"equity": {"total_available_limit": 2000.0}}
        async def order_book(self): return [{"order_id": "1", "status": "Traded"}]
        async def trade_book(self): return []
        async def close(self): pass

    monkeypatch.setattr(api, "InvestRightClient", FakeClient)
    body = client.get("/broker/portfolio").json()
    assert body["holdings"][0]["quantity"] == 2
    assert body["funds"]["equity"]["total_available_limit"] == 2000.0
    orders = client.get("/broker/orders").json()
    assert orders["orders"][0]["status"] == "Traded"


def test_research_allows_any_nse_symbol(monkeypatch):
    """Trade page tickers outside the trading universe are researchable."""

    async def fake_research(symbol, deep=True, refresh=False):
        return {"symbol": symbol, "agent": "google_news_rss", "summary": None,
                "citations": [], "headlines": []}

    monkeypatch.setattr(api, "research_symbol", fake_research)
    resp = client.post("/research/apollohosp")
    assert resp.status_code == 200 and resp.json()["symbol"] == "APOLLOHOSP"


def test_display_name_resolves_from_nse_list():
    from app.news.research import _display_name

    # not in SYMBOL_ALIASES, but in the searchable NSE list
    assert "apollo" in _display_name("APOLLOHOSP").lower()
    # unknown ticker falls back to itself
    assert _display_name("ZZZUNKNOWN").lower() == "zzzunknown"
