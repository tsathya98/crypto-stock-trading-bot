"""Live NSE quotes from yfinance's public endpoint — real values, no login.

Verified empirically during market hours: ``Ticker.fast_info`` is ~13–15s
fresh, not the "15-minute delayed" reputation. This is the default live price
source, which is what makes paper trading and recommendations mark-to-market
against real prices with zero broker setup.
"""

import asyncio
import logging

import yfinance as yf

logger = logging.getLogger(__name__)


def _fast_quote(symbol: str) -> dict:
    """Blocking fast_info read for one NSE ticker (run via to_thread).

    Args:
        symbol: NSE ticker without suffix.

    Returns:
        {"ltp": float, "prev_close": float | None}.

    Raises:
        Exception: yfinance raises for unknown/delisted symbols (verified) —
            that propagation is the 404 trigger upstream.
    """
    info = yf.Ticker(f"{symbol}.NS").fast_info
    price = info["last_price"]
    if price is None:
        raise ValueError(f"No last price for {symbol}")
    prev = info["previous_close"]
    return {"ltp": float(price), "prev_close": float(prev) if prev else None}


async def quote_one(symbol: str) -> dict | None:
    """Live quote for an arbitrary NSE ticker.

    Args:
        symbol: NSE ticker without suffix.

    Returns:
        {"ltp", "prev_close"} or None when yfinance does not know the ticker
        (callers map None to HTTP 404 / order rejection).
    """
    try:
        return await asyncio.to_thread(_fast_quote, symbol)
    except Exception as exc:
        logger.debug("quote_one(%s) failed: %s", symbol, exc)
        return None


async def poll_yf_quotes(symbols: list[str]) -> dict[str, dict]:
    """Fetch quotes for many symbols concurrently, skipping failures.

    Args:
        symbols: NSE tickers without suffix.

    Returns:
        Symbol -> {"ltp", "prev_close"} for every ticker that resolved.
    """
    quotes = await asyncio.gather(*(quote_one(s) for s in symbols))
    return {symbol: quote for symbol, quote in zip(symbols, quotes) if quote}
