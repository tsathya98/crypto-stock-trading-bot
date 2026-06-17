"""Symbol research agents — cached, pre-warmed, with an on-demand deep mode.

Two agents, picked automatically by key availability:

1. **OpenAI web-search agent** (needs OPENAI_API_KEY, which is optional):
   GPT with the built-in `web_search` tool (Responses API) researches the
   symbol live on the Indian web and returns a cited markdown brief.
   Pricing note: OpenAI bills web_search per call, so the DEEP brief runs only
   on an explicit user click (or when ``research_prewarm_deep`` is opted into)
   — the background pre-warmer is keyless-only by default.

2. **Google News search agent** (keyless, always runs):
   Queries the Google News India edition RSS search for the symbol and
   returns fresh headlines. Zero keys, zero cost.

Caching: every report (light or deep) lands in an in-process TTL cache keyed
by symbol, so re-opening a ticker is instant instead of a 1–2 minute wait.
A background pre-warmer (FastAPI lifespan task) keeps the keyless headlines
fresh for the trading universe + any open paper positions during market hours.
Per-symbol single-flight locks stop a click and the warmer from paying for
the same OpenAI call twice.
"""

import asyncio
import logging
import time
from collections import defaultdict
from datetime import datetime

import httpx
from openai import AsyncOpenAI

from app.config.settings import settings
from app.news.engine import SYMBOL_ALIASES, _parse_feed

logger = logging.getLogger(__name__)

PREWARM_IDLE_SECONDS = 120.0  # re-check cadence while the market is closed

_cache: dict[str, dict] = {}  # symbol -> {"ts": epoch, "report": {...}}
_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

GOOGLE_NEWS_SEARCH = "https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"

RESEARCH_PROMPT = """You are an Indian equity research analyst. Research the NSE-listed stock {name} ({symbol}) right now.

Cover, in short markdown sections:
1. **Today's move & why** — price action and the news driving it
2. **Catalysts** — earnings, orders, regulatory, sector tailwinds/headwinds
3. **Street view** — recent analyst/brokerage calls if any
4. **Intraday read** — one paragraph: bullish, bearish, or no-trade for an intraday NSE trader, and why

Rules: India/NSE focus only. Be concrete with numbers and dates. Keep it under 300 words."""

_client = AsyncOpenAI(api_key=settings.openai_api_key) if settings.openai_api_key else None


def available_agents() -> list[dict]:
    """Describe the news/search agents wired into the app and their status.

    Returns:
        One entry per agent with name, kind, key requirement, and active flag.
    """
    return [
        {"name": "Indian RSS Monitor", "kind": "feed", "needs_key": False, "active": True,
         "detail": "ET, Moneycontrol, Livemint, Business Standard — 5 min refresh"},
        {"name": "Google News India", "kind": "feed+search", "needs_key": False, "active": True,
         "detail": "India-edition headlines and per-symbol search (hl=en-IN, gl=IN)"},
        {"name": "GDELT DOC 2.0", "kind": "feed", "needs_key": False, "active": True,
         "detail": "Global news database filtered to sourcecountry:IN, 24h window"},
        {"name": "OpenAI Web Search", "kind": "research", "needs_key": True,
         "active": _client is not None,
         "detail": f"{settings.openai_model} + web_search tool — on-demand cited briefs"},
    ]


def _display_name(symbol: str) -> str:
    """Best search name for a ticker: alias -> NSE list company name -> ticker."""
    if symbol in SYMBOL_ALIASES:
        return SYMBOL_ALIASES[symbol][0]
    from app.data.symbols import NSE_SYMBOLS  # local import: avoid cycles

    return dict(NSE_SYMBOLS).get(symbol, symbol).lower()


_FETCH_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


async def _curl_fallback(url: str) -> str | None:
    """Fetch a URL via the system curl binary.

    Corporate secure-web-gateways often block Python HTTP clients by TLS
    fingerprint while letting curl/browser traffic through — on such machines
    httpx gets a 403 block page where curl returns the real feed.

    Args:
        url: URL to fetch.

    Returns:
        Response body, or None when curl is unavailable or fails.
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            "curl", "-s", "--max-time", "8", "-A", _FETCH_UA, "-L", url,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=10.0)
        return stdout.decode("utf-8", errors="replace") if proc.returncode == 0 else None
    except (OSError, asyncio.TimeoutError):
        return None


async def _google_news_headlines(symbol: str) -> list[dict]:
    """Fetch fresh Google News (India) headlines for one symbol.

    Args:
        symbol: Any NSE ticker (not restricted to the trading universe).

    Returns:
        Up to 8 normalized news items (same shape as the news feed).
    """
    from urllib.parse import quote_plus

    name = _display_name(symbol)
    # quote_plus, not a bare replace — names like "Mahindra & Mahindra" carry
    # a raw "&" that would otherwise truncate the q= parameter.
    url = GOOGLE_NEWS_SEARCH.format(query=quote_plus(f"{name} stock NSE"))
    text: str | None = None
    try:
        async with httpx.AsyncClient(
            timeout=8.0, follow_redirects=True, headers={"User-Agent": _FETCH_UA},
        ) as client:
            resp = await client.get(url)
        if resp.status_code == 200:
            text = resp.text
    except httpx.HTTPError:
        pass
    if text is None:  # blocked/unreachable for Python clients — try system curl
        text = await _curl_fallback(url)
    if text is None:
        return []
    return _parse_feed("Google News IN", text)[:8]


async def _openai_brief(symbol: str) -> tuple[str | None, list[dict]]:
    """Run the OpenAI web-search agent for a cited research brief.

    Args:
        symbol: NSE ticker.

    Returns:
        (markdown_summary, citations) — (None, []) when no key is configured
        or the call fails; callers fall back to headlines-only.
    """
    if _client is None:
        return None, []
    name = _display_name(symbol).title()
    try:
        response = await asyncio.wait_for(
            _client.responses.create(
                model=settings.openai_model,
                tools=[{"type": "web_search"}],
                input=RESEARCH_PROMPT.format(name=name, symbol=symbol),
            ),
            timeout=150.0,  # gpt-5.5 + web_search regularly takes 60-90s
        )
        citations = []
        for output in getattr(response, "output", []) or []:
            for content in getattr(output, "content", []) or []:
                for ann in getattr(content, "annotations", []) or []:
                    if getattr(ann, "type", "") == "url_citation":
                        citations.append({"title": getattr(ann, "title", ""), "url": getattr(ann, "url", "")})
        # dedupe citations by url, keep order
        seen: set[str] = set()
        citations = [c for c in citations if c["url"] and not (c["url"] in seen or seen.add(c["url"]))]
        return response.output_text, citations
    except Exception:  # timeout, rate limit, model lacks web_search — degrade gracefully
        return None, []


def cached_research(symbol: str, max_age_seconds: float | None = None) -> dict | None:
    """Return the cached report for a symbol, if still fresh.

    Args:
        symbol: NSE ticker.
        max_age_seconds: Freshness window; defaults to the configured TTL.

    Returns:
        The cached report (tagged ``cached: True``) or None.
    """
    ttl = max_age_seconds if max_age_seconds is not None else settings.research_cache_minutes * 60
    entry = _cache.get(symbol)
    if entry is None or time.time() - entry["ts"] >= ttl:
        return None
    return {**entry["report"], "cached": True}


async def research_symbol(symbol: str, deep: bool = True, refresh: bool = False) -> dict:
    """Research one symbol, serving from the TTL cache when possible.

    Args:
        symbol: NSE ticker, e.g. "RELIANCE".
        deep: Also run the (billed, 60–150s) OpenAI web-search brief. A light
            run (False) fetches just the keyless headlines in ~1s.
        refresh: Bypass the cache and rebuild.

    Returns:
        {symbol, agent, summary, citations, headlines, generated_at, cached}.
        summary/citations are None/empty for light runs or when keyless.
    """
    async with _locks[symbol]:  # single-flight: click + prewarm share one run
        if not refresh:
            hit = cached_research(symbol)
            # A headlines-only cache entry can't satisfy a deep request.
            if hit and (not deep or hit["summary"] or _client is None):
                return hit
        if deep:
            headlines, (summary, citations) = await asyncio.gather(
                _google_news_headlines(symbol), _openai_brief(symbol)
            )
        else:
            headlines, (summary, citations) = await _google_news_headlines(symbol), (None, [])
            stale = _cache.get(symbol, {}).get("report", {})
            # Keep an earlier (even stale) AI brief rather than dropping it.
            summary, citations = stale.get("summary"), stale.get("citations", [])
        report = {
            "symbol": symbol,
            "agent": "openai_web_search" if summary else "google_news_rss",
            "summary": summary,
            "citations": citations,
            "headlines": headlines,
            "generated_at": datetime.now().astimezone().isoformat(),
            "cached": False,
        }
        _cache[symbol] = {"ts": time.time(), "report": report}
        return report


def _prewarm_symbols() -> list[str]:
    """Symbols worth keeping fresh: the universe + open paper positions."""
    from app.config.instruments import INSTRUMENTS
    from app.reco.portfolio import _load  # open paper book

    symbols = list(INSTRUMENTS)
    try:
        symbols += [p["symbol"] for p in _load()["open"].values()]
    except Exception:  # a corrupt portfolio file must never kill the warmer
        pass
    return list(dict.fromkeys(symbols))


async def prewarm_research() -> None:
    """Background task: keep research warm so the Trade page is instant.

    Refreshes the keyless headlines (and the AI brief too only when
    ``research_prewarm_deep`` is opted into — it is billed per call) for the
    universe + open positions, once per cache TTL during market hours.
    Runs as a FastAPI lifespan task; exits only on cancellation.
    """
    from app.data.live import is_market_open

    if not settings.research_prewarm:
        return
    deep = settings.research_prewarm_deep and _client is not None
    logger.info("Research pre-warmer started (deep=%s)", deep)
    try:
        while True:
            if not is_market_open():
                await asyncio.sleep(PREWARM_IDLE_SECONDS)
                continue
            for symbol in _prewarm_symbols():
                if cached_research(symbol) is None:
                    try:
                        await research_symbol(symbol, deep=deep)
                    except Exception as exc:
                        logger.warning("prewarm %s failed: %s", symbol, exc)
                    await asyncio.sleep(2.0)  # be polite to Google News
            await asyncio.sleep(settings.research_cache_minutes * 60 / 2)
    except asyncio.CancelledError:
        pass
