"""Telegram notifications: trade alerts and the twice-daily summary reports.

Free: create a bot via @BotFather, put TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID
in .env. All functions are no-ops when the token is not configured.
"""

import logging

import httpx
import pandas as pd

from app.config.instruments import INSTRUMENTS
from app.config.settings import settings

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org"
NOTIFY_TIMEOUT = httpx.Timeout(15.0)


async def send_telegram(text: str) -> bool:
    """Send a message to the configured Telegram chat.

    Args:
        text: Message body (plain text).

    Returns:
        True if sent, False if disabled or the request failed.
    """
    if not (settings.telegram_bot_token and settings.telegram_chat_id):
        return False
    url = f"{TELEGRAM_API}/bot{settings.telegram_bot_token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=NOTIFY_TIMEOUT) as client:
            resp = await client.post(url, json={"chat_id": settings.telegram_chat_id, "text": text})
            return resp.status_code == 200
    except httpx.HTTPError as exc:
        logger.error("Telegram send failed: %s", exc)
        return False


def build_premarket_report() -> str:
    """Build the ~8:45 AM pre-market brief: watchlist and strategy assignments.

    Returns:
        Plain-text report string.
    """
    lines = ["📋 Pre-market brief", f"Capital: ₹{settings.capital:,.0f}", "Watchlist:"]
    for symbol, info in INSTRUMENTS.items():
        lines.append(f"  {symbol} [{info['sector']}] -> {info['strategy']}")
    lines.append(
        f"Risk: {settings.risk_per_trade_pct}%/trade, kill switch at -{settings.max_daily_loss_pct}%, "
        f"square-off {settings.square_off.strftime('%H:%M')}"
    )
    return "\n".join(lines)


def build_postmarket_report(trades: pd.DataFrame, day_pnl: float, halted: bool) -> str:
    """Build the ~4:00 PM post-market report: trades taken, P&L, rule events.

    Args:
        trades: Today's closed trades (ledger schema).
        day_pnl: Realised P&L for the day in INR.
        halted: Whether the daily kill switch tripped.

    Returns:
        Plain-text report string.
    """
    lines = ["📊 Post-market report", f"Day P&L: ₹{day_pnl:,.2f}", f"Trades: {len(trades)}"]
    for row in trades.itertuples():
        lines.append(
            f"  {row.side} {row.qty} {row.symbol} @ {row.entry_price} -> {row.exit_price} "
            f"({row.exit_reason}) net ₹{row.net_pnl:,.2f}"
        )
    if halted:
        lines.append("⚠️ KILL SWITCH tripped - trading halted intraday.")
    return "\n".join(lines)
