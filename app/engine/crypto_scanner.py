"""Market scanner — rank the whole quote-currency universe by signal strength.

This is the answer to "why only three coins?". Instead of a fixed watchlist, it
takes **one** all-markets ticker call to rank every spot pair in the quote
currency by 24h quote volume (liquidity), reads the most-liquid slice through the
**same** ``analyze_candles`` signal concurrently, and returns the results
best-first (BUY-eligible by confidence, then the rest). Brain A builds its trading
universe from this each tick; the MCP ``scan`` tool exposes it to Brain B.

Network-bounded by design: 1 markets + 1 ticker + at most ``universe`` candle
calls, the candle reads gated by a semaphore — a scan is a handful of requests,
not hundreds, and a market that errors is simply skipped (resilient).
"""

import asyncio

from app.engine.coindcx import CoinDCXClient, CoinDCXError
from app.engine.crypto_signal import analyze_candles

_SCAN_CONCURRENCY = 5  # max simultaneous candle reads per scan (bounded back-pressure)


async def _signal_for(
    client: CoinDCXClient, sem: asyncio.Semaphore, market: str, pair: str, interval: str, limit: int
) -> dict | None:
    """Read one market's candles (under the semaphore) and return its signal.

    Args:
        client: An open CoinDCX client.
        sem: Concurrency limiter shared across the scan.
        market: Market symbol (e.g. ``"BTCINR"``).
        pair: Public candles pair code (e.g. ``"I-BTC_INR"``).
        interval: Candle interval.
        limit: Candles to fetch.

    Returns:
        The ``analyze_candles`` dict tagged with ``market``, or ``None`` if the
        candle fetch failed.
    """
    async with sem:
        try:
            candles = await client.candles(pair, interval=interval, limit=limit)
        except CoinDCXError:
            return None
    sig = analyze_candles(candles)
    sig["market"] = market
    return sig


async def liquid_markets(
    client: CoinDCXClient, *, quote: str = "INR", n: int = 20
) -> list[tuple[str, str]]:
    """Return the ``n`` most-liquid ``(market, pair)`` pairs for a quote currency.

    Liquidity = 24h base volume × last price (quote-currency turnover), from one
    all-markets ticker call. Shared by the scanner and the walk-forward runner so
    "the universe" is defined one way.

    Args:
        client: An open CoinDCX client.
        quote: Quote currency; markets matched by ``coindcx_name`` suffix.
        n: How many of the most-liquid markets to return.

    Returns:
        ``[(market, pair), ...]`` ordered most-liquid first.
    """
    pairs = {
        r["coindcx_name"]: r["pair"]
        for r in await client.markets()
        if r.get("coindcx_name", "").endswith(quote) and r.get("pair")
    }
    volume = {
        t["market"]: float(t.get("volume", 0) or 0) * float(t.get("last_price", 0) or 0)
        for t in await client.ticker()
    }
    ranked = sorted(pairs, key=lambda m: volume.get(m, 0.0), reverse=True)[:n]
    return [(m, pairs[m]) for m in ranked]


async def scan_markets(
    client: CoinDCXClient,
    *,
    quote: str = "INR",
    interval: str = "1h",
    limit: int = 120,
    universe: int = 20,
    top_n: int = 8,
    min_confidence: float = 0.6,
) -> list[dict]:
    """Rank the quote-currency universe by liquidity, read it through the signal.

    Args:
        client: An open CoinDCX client.
        quote: Quote currency to scan (``"INR"`` / ``"USDT"``); markets are matched
            by ``coindcx_name`` suffix.
        interval: Candle interval for the signal read.
        limit: Candles per market (≥ the signal's regime EMA period).
        universe: How many of the most-liquid markets to actually read (bounds load).
        top_n: How many ranked signals to return.
        min_confidence: BUY confidence threshold used only for ordering (BUYs at or
            above it sort first); the caller still enforces its own entry threshold.

    Returns:
        Up to ``top_n`` signal dicts (each tagged with ``market``), sorted
        best-first: BUY-eligible by confidence, then everything else by confidence.
    """
    ranked = await liquid_markets(client, quote=quote, n=universe)
    sem = asyncio.Semaphore(_SCAN_CONCURRENCY)
    results = await asyncio.gather(
        *(_signal_for(client, sem, m, pair, interval, limit) for m, pair in ranked)
    )
    signals = [s for s in results if s and s.get("side")]
    signals.sort(
        key=lambda s: (s["side"] == "BUY" and s["confidence"] >= min_confidence, s["confidence"]),
        reverse=True,
    )
    return signals[:top_n]
