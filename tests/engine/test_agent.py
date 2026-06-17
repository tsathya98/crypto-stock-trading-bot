"""Tests for app/engine/agent.py."""

import json
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

import app.engine.agent as agent_module
from app.config.settings import settings
from app.config.enums import Side
from app.data.models import Candle
from app.engine.agent import AgentDecision, TradingAgent, _build_context
from app.strategies.base import Signal

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture
def signal():
    """Standard BUY signal for RELIANCE."""
    return Signal(
        symbol="RELIANCE",
        side=Side.BUY,
        entry=1420.0,
        stop=1404.0,
        target=1452.0,
        reason="5m ORB breakout above 1418.75",
    )


@pytest.fixture
def candle_ts():
    """Mid-morning candle timestamp."""
    return datetime(2026, 6, 10, 10, 45, tzinfo=IST)


@pytest.fixture
def candle_history(candle_ts):
    """12 candles of gentle uptrend for RELIANCE."""
    base_ts = candle_ts.replace(hour=9, minute=15, second=0, microsecond=0)
    candles = []
    for i in range(12):
        ts = base_ts + timedelta(minutes=i * 5)
        base = 1400.0 + i * 2
        candles.append(Candle(symbol="RELIANCE", ts=ts, open=base, high=base + 3, low=base - 1, close=base + 1, volume=50000))
    return candles


def _mock_openai_response(action="APPROVE", stop_override=None, target_override=None, reason="Strong momentum", confidence=0.85):
    """Build a mock OpenAI chat completion response."""
    payload = json.dumps({
        "action": action,
        "stop_override": stop_override,
        "target_override": target_override,
        "reason": reason,
        "confidence": confidence,
    })
    choice = MagicMock()
    choice.message.content = payload
    usage = MagicMock()
    usage.total_tokens = 150
    response = MagicMock()
    response.choices = [choice]
    response.usage = usage
    return response


async def test_evaluate_returns_approve_when_api_succeeds(signal, candle_ts, candle_history, monkeypatch):
    """Happy path: API returns APPROVE and decision is returned with correct fields."""
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    ta = TradingAgent()
    ta._client.chat.completions.create = AsyncMock(return_value=_mock_openai_response("APPROVE"))
    decision = await ta.evaluate(signal, candle_ts, candle_history, 1, -200.0)
    assert decision.action == "APPROVE"
    assert decision.confidence == 0.85
    assert decision.tokens_used == 150
    await ta.close()


async def test_evaluate_returns_skip(signal, candle_ts, candle_history, monkeypatch):
    """API returns SKIP → decision action is SKIP."""
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    ta = TradingAgent()
    ta._client.chat.completions.create = AsyncMock(return_value=_mock_openai_response("SKIP", reason="Choppy price action"))
    decision = await ta.evaluate(signal, candle_ts, candle_history, 0, 0.0)
    assert decision.action == "SKIP"
    assert "Choppy" in decision.reason
    await ta.close()


async def test_evaluate_returns_modify_with_overrides(signal, candle_ts, candle_history, monkeypatch):
    """API returns MODIFY with stop/target overrides → fields populated."""
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    ta = TradingAgent()
    ta._client.chat.completions.create = AsyncMock(
        return_value=_mock_openai_response("MODIFY", stop_override=1400.0, target_override=1460.0)
    )
    decision = await ta.evaluate(signal, candle_ts, candle_history, 0, 0.0)
    assert decision.action == "MODIFY"
    assert decision.stop_override == 1400.0
    assert decision.target_override == 1460.0
    await ta.close()


async def test_evaluate_fallback_on_timeout(signal, candle_ts, candle_history, monkeypatch):
    """A timeout on the API call returns a fallback APPROVE decision."""
    import asyncio
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    monkeypatch.setattr(settings, "agent_timeout_seconds", 0.01)
    monkeypatch.setattr(settings, "agent_max_retries", 0)

    async def _slow(*args, **kwargs):
        await asyncio.sleep(10)

    ta = TradingAgent()
    ta._client.chat.completions.create = AsyncMock(side_effect=_slow)
    decision = await ta.evaluate(signal, candle_ts, candle_history, 0, 0.0)
    assert decision.action == "APPROVE"
    assert decision.tokens_used == 0
    await ta.close()


async def test_circuit_breaker_disables_after_n_failures(signal, candle_ts, candle_history, monkeypatch):
    """After threshold consecutive failures the agent is disabled and always returns APPROVE."""
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    monkeypatch.setattr(settings, "agent_max_retries", 0)
    monkeypatch.setattr(settings, "agent_circuit_breaker_threshold", 2)

    ta = TradingAgent()
    ta._client.chat.completions.create = AsyncMock(side_effect=RuntimeError("network error"))

    for _ in range(3):
        decision = await ta.evaluate(signal, candle_ts, candle_history, 0, 0.0)
        assert decision.action == "APPROVE"

    assert ta._disabled
    await ta.close()


async def test_evaluate_no_api_key_returns_passthrough(signal, candle_ts, candle_history, monkeypatch):
    """No API key configured → immediate APPROVE without any network call."""
    monkeypatch.setattr(settings, "openai_api_key", "")
    ta = TradingAgent()
    ta._client.chat.completions.create = AsyncMock()
    decision = await ta.evaluate(signal, candle_ts, candle_history, 0, 0.0)
    assert decision.action == "APPROVE"
    ta._client.chat.completions.create.assert_not_called()
    await ta.close()


async def test_cache_hit_skips_api_call(signal, candle_ts, candle_history, monkeypatch):
    """The second call for the same (symbol, side, entry) uses the cached decision."""
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    ta = TradingAgent()
    ta._client.chat.completions.create = AsyncMock(return_value=_mock_openai_response("APPROVE"))

    d1 = await ta.evaluate(signal, candle_ts, candle_history, 0, 0.0)
    d2 = await ta.evaluate(signal, candle_ts, candle_history, 1, -100.0)  # same signal, different portfolio

    assert d1 is d2
    assert ta._client.chat.completions.create.call_count == 1
    await ta.close()


def test_build_context_contains_required_keys(signal, candle_ts, candle_history):
    """_build_context produces valid JSON with all expected top-level keys."""
    ctx = _build_context(signal, candle_ts, candle_history, 2, -500.0)
    data = json.loads(ctx)
    assert "signal" in data
    assert "market_context" in data
    assert "portfolio" in data
    assert data["signal"]["symbol"] == "RELIANCE"
    assert data["signal"]["side"] == "BUY"
    assert data["market_context"]["minutes_to_square_off"] >= 0
    assert data["portfolio"]["open_positions"] == 2


def test_build_context_handles_no_target(candle_ts, candle_history):
    """A signal with target=0 does not crash and omits risk_reward_ratio."""
    no_target = Signal(symbol="RELIANCE", side=Side.BUY, entry=1420.0, stop=1404.0, target=0.0, reason="test")
    ctx = _build_context(no_target, candle_ts, candle_history, 0, 0.0)
    data = json.loads(ctx)
    assert data["signal"]["target"] is None
    assert data["signal"]["risk_reward_ratio"] is None


def test_build_context_handles_sparse_history(signal, candle_ts):
    """With fewer than 15 candles ATR is omitted; context still serialises cleanly."""
    sparse = [Candle("RELIANCE", candle_ts, 1420, 1425, 1415, 1422, 0)]
    ctx = _build_context(signal, candle_ts, sparse, 0, 0.0)
    data = json.loads(ctx)
    assert data["market_context"]["atr_14"] is None
    assert len(data["market_context"]["recent_candles"]) == 1
