"""Stock discovery — surface recommended stocks beyond the trading universe.

Ranks the full searchable NSE list (app.data.symbols) by the same proven quant
composite used in quant mode (volatility-adjusted momentum + 200-DMA trend +
52-week-high proximity + RSI), then decorates the top names with yfinance
analyst recommendation counts (strongBuy/buy/hold/sell). InvestRight has no
recommendations endpoint, so yfinance is the public source of record here.

One bulk yfinance download covers all symbols; results are cached in-process
for an hour (daily factors don't move intraday).
"""

import asyncio
import logging
import time

import pandas as pd
import yfinance as yf

from app.data.symbols import NSE_SYMBOLS
from app.reco.quant import DAILY_LOOKBACK_DAYS, score_closes

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 3600
ANALYST_TOP_N = 12  # only decorate the leaders — one HTTP call per symbol

_cache: dict = {"ts": 0.0, "items": []}


def _bulk_daily_closes(symbols: list[str]) -> dict[str, list[float]]:
    """One bulk yfinance download -> symbol -> daily close list (blocking)."""
    tickers = [f"{s}.NS" for s in symbols]
    df = yf.download(
        tickers,
        period=f"{DAILY_LOOKBACK_DAYS}d",
        interval="1d",
        progress=False,
        auto_adjust=False,
        group_by="ticker",
        threads=True,
    )
    out: dict[str, list[float]] = {}
    for symbol in symbols:
        try:
            closes = df[f"{symbol}.NS"]["Close"].dropna()
            if len(closes):
                out[symbol] = [float(c) for c in closes]
        except KeyError:
            continue
    return out


def _analyst_summary(symbol: str) -> dict | None:
    """Latest analyst recommendation counts for a symbol (blocking, tolerant)."""
    try:
        df = yf.Ticker(f"{symbol}.NS").recommendations_summary
        if df is None or df.empty:
            return None
        row = df.iloc[0]  # period "0m" = current month
        counts = {k: int(row[k]) for k in ("strongBuy", "buy", "hold", "sell", "strongSell")}
        total = sum(counts.values())
        if total == 0:
            return None
        counts["total"] = total
        counts["buy_pct"] = round((counts["strongBuy"] + counts["buy"]) / total * 100, 1)
        return counts
    except Exception as exc:  # analyst data is decoration — never fail discovery
        logger.warning("analyst summary failed for %s: %s", symbol, exc)
        return None


def _build(limit: int) -> list[dict]:
    """Blocking discovery build: bulk closes -> quant rank -> analyst decorate."""
    symbols = [s for s, _ in NSE_SYMBOLS]
    names = dict(NSE_SYMBOLS)
    closes_by_symbol = _bulk_daily_closes(symbols)
    scored = []
    for symbol, closes in closes_by_symbol.items():
        result = score_closes(closes)
        if result["label"] == "No data":
            continue
        scored.append({
            "symbol": symbol,
            "name": names.get(symbol, symbol),
            "close": round(closes[-1], 2),
            "score": result["score"],
            "label": result["label"],
            "detail": result["detail"],
            "components": result["components"],
            "analyst": None,
        })
    scored.sort(key=lambda r: r["score"], reverse=True)
    top = scored[: max(limit, ANALYST_TOP_N)]
    for item in top[:ANALYST_TOP_N]:
        item["analyst"] = _analyst_summary(item["symbol"])
    return top


async def discover(limit: int = 10, refresh: bool = False) -> dict:
    """Ranked stock ideas across the searchable NSE list, cached for an hour.

    Args:
        limit: How many top-ranked symbols to return.
        refresh: Force a rebuild even when the cache is fresh.

    Returns:
        {generated_at, source, items: [...]} sorted by quant score descending.
    """
    if refresh or not _cache["items"] or time.time() - _cache["ts"] > CACHE_TTL_SECONDS:
        _cache["items"] = await asyncio.to_thread(_build, limit)
        _cache["ts"] = time.time()
    return {
        "generated_at": pd.Timestamp.fromtimestamp(_cache["ts"], tz="Asia/Kolkata").isoformat(),
        "source": "quant factor rank (momentum/200DMA/52w-high/RSI) + yfinance analyst ratings",
        "items": _cache["items"][:limit],
    }
