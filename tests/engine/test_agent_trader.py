"""Tests for app/engine/agent_trader — autonomous loop, guards, kill switch.

place_live_order, recommendations, and prices are all mocked — no real orders,
no network.
"""

import pytest

import app.engine.agent_trader as agent


@pytest.fixture(autouse=True)
def wired(tmp_path, monkeypatch):
    """Point state at a temp file, enable the Agent, and stub its dependencies."""
    monkeypatch.setattr(agent, "STATE_PATH", tmp_path / "agent" / "state.json")
    monkeypatch.setattr(agent, "is_market_open", lambda: True)
    monkeypatch.setattr(agent, "get_runtime", lambda: {
        "agent_enabled": True, "agent_max_positions": 3, "agent_per_trade_budget": 10000.0,
        "max_investment": 10000.0,
    })

    placed = []

    async def fake_place(symbol, side, qty, confirm=False, product="INTRADAY", is_exit=False):
        placed.append({"symbol": symbol, "side": side, "qty": qty, "is_exit": is_exit})
        # simulate a dry-run fill at a round price
        return {"dry_run": True, "limit_price": 100.0, "order_id": None, "status": "dry_run"}

    monkeypatch.setattr(agent, "place_live_order", fake_place)
    agent._placed = placed  # expose for assertions
    return placed


def _reco(symbol, side="BUY", price=100.0, stop=98.0, target=104.0):
    return {"symbol": symbol, "side": side, "horizon": "INTRADAY", "price": price,
            "stop": stop, "target": target, "qty": 1, "rationale": f"{side} {symbol}"}


async def test_opens_up_to_max_positions(monkeypatch, wired):
    """The Agent fills exactly agent_max_positions slots from the candidates."""
    monkeypatch.setattr(agent, "get_prices", lambda: {})
    async def recos():
        return [_reco("INFY"), _reco("TCS"), _reco("RELIANCE"), _reco("SBIN")]
    monkeypatch.setattr(agent, "generate_recommendations", recos)
    # before the 15:00 cutoff
    import datetime as _dt
    monkeypatch.setattr(agent, "datetime", _FrozenTime(_dt.time(11, 0)))

    state = await agent.agent_tick()
    assert len(state["open"]) == 3  # capped at max_positions
    assert {p["symbol"] for p in state["open"].values()} == {"INFY", "TCS", "RELIANCE"}
    assert all(o["is_exit"] is False for o in wired)


async def test_sizes_to_budget(monkeypatch, wired):
    """Quantity = floor(per-trade budget / price)."""
    monkeypatch.setattr(agent, "get_prices", lambda: {})
    async def recos():
        return [_reco("INFY", price=400.0)]  # 10000 / 400 = 25
    monkeypatch.setattr(agent, "generate_recommendations", recos)
    import datetime as _dt
    monkeypatch.setattr(agent, "datetime", _FrozenTime(_dt.time(11, 0)))
    state = await agent.agent_tick()
    assert state["open"]["INFY"]["qty"] == 25


async def test_exits_on_target(monkeypatch, wired):
    """An open position past its target is flattened with a closing order."""
    import datetime as _dt
    monkeypatch.setattr(agent, "datetime", _FrozenTime(_dt.time(11, 0)))
    monkeypatch.setattr(agent, "generate_recommendations", _none)
    # seed an open BUY whose target (104) is hit at price 105
    agent._save({**agent._empty_state(), "day": _dt.datetime.now().date().isoformat(),
                 "open": {"INFY": {"symbol": "INFY", "side": "BUY", "qty": 10,
                                   "entry_price": 100.0, "stop": 98.0, "target": 104.0,
                                   "entry_ts": "x"}}})
    monkeypatch.setattr(agent, "get_prices", lambda: {"INFY": {"price": 105.0, "live": True}})
    state = await agent.agent_tick()
    assert "INFY" not in state["open"]
    assert state["closed"][-1]["exit_reason"] == "TARGET"
    assert any(o["is_exit"] for o in wired)


async def test_square_off_flattens_after_cutoff(monkeypatch, wired):
    """At/after 15:20 every open position is squared off."""
    import datetime as _dt
    monkeypatch.setattr(agent, "datetime", _FrozenTime(_dt.time(15, 25)))
    monkeypatch.setattr(agent, "generate_recommendations", _none)
    agent._save({**agent._empty_state(), "day": _dt.datetime.now().date().isoformat(),
                 "open": {"INFY": {"symbol": "INFY", "side": "BUY", "qty": 10,
                                   "entry_price": 100.0, "stop": 98.0, "target": 999.0,
                                   "entry_ts": "x"}}})
    monkeypatch.setattr(agent, "get_prices", lambda: {"INFY": {"price": 101.0, "live": True}})
    state = await agent.agent_tick()
    assert state["open"] == {}
    assert state["closed"][-1]["exit_reason"] == "SQUARE_OFF"


async def test_kill_switch_halts_and_flattens(monkeypatch, wired):
    """A day loss past the limit halts the Agent and squares everything off."""
    import datetime as _dt
    monkeypatch.setattr(agent, "datetime", _FrozenTime(_dt.time(11, 0)))
    monkeypatch.setattr(agent, "generate_recommendations", _none)
    # limit = 3 * 10000 * 3% = 900; seed day_pnl below it
    agent._save({**agent._empty_state(), "day": _dt.datetime.now().date().isoformat(),
                 "day_pnl": -950.0,
                 "open": {"INFY": {"symbol": "INFY", "side": "BUY", "qty": 10,
                                   "entry_price": 100.0, "stop": 0, "target": 0,
                                   "entry_ts": "x"}}})
    monkeypatch.setattr(agent, "get_prices", lambda: {"INFY": {"price": 100.0, "live": True}})
    state = await agent.agent_tick()
    assert state["halted"] is True
    assert state["open"] == {}  # flattened
    assert state["closed"][-1]["exit_reason"] == "KILL_SWITCH"


async def test_disabled_agent_is_idle(monkeypatch, wired):
    """With agent_enabled False, no candidates are fetched and nothing trades."""
    monkeypatch.setattr(agent, "get_runtime", lambda: {
        "agent_enabled": False, "agent_max_positions": 3, "agent_per_trade_budget": 10000.0,
        "max_investment": 10000.0})
    async def boom():
        raise AssertionError("must not generate recos when disabled")
    monkeypatch.setattr(agent, "generate_recommendations", boom)
    state = await agent.agent_tick()
    assert state["open"] == {}


async def _none():
    return []


class _FrozenTime:
    """datetime stand-in with a fixed IST time but a real today()."""

    def __init__(self, t):
        import datetime as _dt
        self._t = t
        self._dt = _dt

    def now(self, tz=None):
        d = self._dt.date.today()
        return self._dt.datetime(d.year, d.month, d.day, self._t.hour, self._t.minute, tzinfo=tz)
