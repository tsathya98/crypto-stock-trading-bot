"""Tests for app/notify.py."""

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pandas as pd

from app.config.settings import settings
from app.notify import build_postmarket_report, build_premarket_report, send_telegram


def _mock_async_client(post_result):
    """Build a patched httpx.AsyncClient context manager whose post() returns or raises."""
    client = MagicMock()
    if isinstance(post_result, Exception):
        client.post = AsyncMock(side_effect=post_result)
    else:
        client.post = AsyncMock(return_value=post_result)
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(return_value=client)
    manager.__aexit__ = AsyncMock(return_value=False)
    return manager, client


async def test_send_telegram_disabled_without_token(monkeypatch):
    """No credentials means a quiet no-op returning False."""
    monkeypatch.setattr(settings, "telegram_bot_token", "")
    assert await send_telegram("hello") is False


async def test_send_telegram_success(monkeypatch):
    """A 200 response reports success."""
    monkeypatch.setattr(settings, "telegram_bot_token", "token")
    monkeypatch.setattr(settings, "telegram_chat_id", "123")
    manager, client = _mock_async_client(MagicMock(status_code=200))
    with patch("app.notify.httpx.AsyncClient", return_value=manager):
        assert await send_telegram("hello") is True
    client.post.assert_called_once()


async def test_send_telegram_http_error(monkeypatch):
    """Transport errors are swallowed and reported as False."""
    monkeypatch.setattr(settings, "telegram_bot_token", "token")
    monkeypatch.setattr(settings, "telegram_chat_id", "123")
    manager, _ = _mock_async_client(httpx.ConnectError("down"))
    with patch("app.notify.httpx.AsyncClient", return_value=manager):
        assert await send_telegram("hello") is False


def test_premarket_report_lists_universe():
    """The morning brief includes the watchlist and risk settings."""
    report = build_premarket_report()
    assert "RELIANCE" in report
    assert "square-off" in report


def test_postmarket_report_summarises_day():
    """The evening report includes trades, P&L, and the kill-switch flag."""
    trades = pd.DataFrame(
        {
            "side": ["BUY"], "qty": [10], "symbol": ["RELIANCE"],
            "entry_price": [100.0], "exit_price": [102.0],
            "exit_reason": ["TARGET"], "net_pnl": [15.0],
        }
    )
    report = build_postmarket_report(trades, day_pnl=15.0, halted=True)
    assert "RELIANCE" in report
    assert "KILL SWITCH" in report
    assert "₹15.00" in report
