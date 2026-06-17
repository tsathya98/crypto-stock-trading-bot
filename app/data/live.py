"""Live price service: polls quotes into an in-memory cache, with fallback.

Runs as a FastAPI lifespan background task. The source is selected by
``settings.price_source``:

* ``yfinance`` (default) — free public NSE quotes, no broker login or IP
  whitelist needed.
* ``investright`` — broker ``fetch-ltp`` polling; needs the daily token and a
  whitelisted IP.

Either way the same ``_live`` cache is populated. On a closed market, fetch
error, or missing token the service idles and ``get_prices()`` falls back to
the last stored candle close tagged ``live: false`` (DELAYED).

**Strictly read-only** — only quotes and the security master, never orders.
"""

import asyncio
import logging
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from app.config.instruments import INSTRUMENTS
from app.config.settings import settings
from app.data.store import last_close
from app.data.yf_live import poll_yf_quotes

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")

STALE_AFTER_SECONDS = 120.0  # a quote older than this falls back to DELAYED
IDLE_SLEEP_SECONDS = 30.0  # poll cadence while the market is closed

# Candidate security-master columns — the portal has changed layout before, so
# resolve_security_ids logs the real columns whenever it can't match these.
# Security-master columns. Verified against the real CSV (header:
#   exchange, security_id, instrument_segment, ..., exch_security_id,
#   symbol_name, underline_symbol, ...). Matching is tolerant
# (case/space/underscore-insensitive) so portal layout drift doesn't silently
# break resolution; run scripts/inspect_security_master.py to re-confirm.
#
# CRUCIAL: for an EQUITY row, `security_id` is the ALPHANUMERIC order id (e.g.
# RELIANCE -> RELINDEQNR, M&M -> MAHMAHEQNR) that place_order needs, while
# `exch_security_id` is the NUMERIC LTP token (RELIANCE -> 2885). A symbol like
# M&M has ~560 option rows too, so filtering to instrument_segment=EQUITY is
# mandatory — without it we could place a real order on a Mahindra OPTION.
_SYMBOL_COL_PRIORITY = (
    "SYMBOL_NAME", "TRADING_SYMBOL", "TRADINGSYMBOL", "SYMBOL", "TICKER",
    "SCRIP_SYMBOL", "DISPLAY_NAME", "SECURITY_SYMBOL", "UNDERLINE_SYMBOL",
)
_ORDER_ID_COL_PRIORITY = (
    "SECURITY_ID", "SECURITYID", "SCRIP_ID", "SCRIP_CODE", "SCRIPCODE",
)
_LTP_ID_COL_PRIORITY = (
    "EXCH_SECURITY_ID", "EXCHANGE_TOKEN", "TOKEN", "INSTRUMENT_TOKEN", "SECURITY_ID",
)
_EXCHANGE_COL_PRIORITY = ("EXCHANGE", "EXCH", "EXCH_SEG", "EXCHANGE_SEGMENT", "SEGMENT")
_SERIES_COL_PRIORITY = (
    "INSTRUMENT_SEGMENT", "SERIES", "INSTRUMENT", "INSTRUMENT_TYPE", "INSTRUMENTTYPE",
    "INSTRUMENT_NAME", "INSTR_TYPE", "SECURITY_TYPE",
)
_EQUITY_SERIES = {"EQ", "EQUITY", "EQUITIES", "ES", "A", "B", "BE"}

_live: dict[str, dict] = {}  # symbol -> {price, change_pct, ts}
_status: dict = {"running": False, "live": False, "market_open": False,
                 "last_poll": None, "error": None}


def is_market_open(now: datetime | None = None) -> bool:
    """Whether NSE is currently in its trading session (IST, weekdays).

    Args:
        now: Override for testing; defaults to the current IST time.

    Returns:
        True between market open and close on Monday–Friday.
    """
    now = now or datetime.now(IST)
    if now.weekday() >= 5:
        return False
    return settings.market_open <= now.time() < settings.market_close


def get_prices() -> dict[str, dict]:
    """Prices for the trading universe: live when fresh, DELAYED otherwise.

    Returns:
        Symbol -> {"price", "live", "change_pct"}. Symbols with neither a
        fresh quote nor any stored history are omitted.
    """
    now = time.time()
    prices: dict[str, dict] = {}
    for symbol in INSTRUMENTS:
        quote = _live.get(symbol)
        if quote and now - quote["ts"] < STALE_AFTER_SECONDS:
            prices[symbol] = {"price": quote["price"], "live": True,
                              "change_pct": quote["change_pct"]}
            continue
        close = last_close(symbol)
        if close is not None:
            prices[symbol] = {"price": close, "live": False, "change_pct": None}
    return prices


def feed_status() -> dict:
    """Live feed health for the dashboard.

    Returns:
        {running, live, market_open, last_poll, error, source}.
    """
    return {**_status, "market_open": is_market_open(), "source": settings.price_source}


async def resolve_security_ids(symbols: list[str], for_ltp: bool = False) -> dict[str, str]:
    """Map NSE tickers to InvestRight security ids via the security master.

    Shared by the live collector, the live order broker, and the LTP poller.

    Args:
        symbols: NSE tickers to resolve.
        for_ltp: Return the numeric LTP token (`exch_security_id`) instead of the
            alphanumeric order id (`security_id`). Orders need the latter.

    Returns:
        Symbol -> id; unresolved symbols are absent.

    Raises:
        InvestRightError: When no daily token is cached or the download fails.
    """
    from app.engine.investright import InvestRightClient, load_access_token

    client = InvestRightClient(load_access_token())
    try:
        master = await client.security_master()
    finally:
        await client.close()
    return resolve_from_master(master, symbols, for_ltp=for_ltp)


def _squash(value: object) -> str:
    """Uppercase and drop every non-alphanumeric char (for fuzzy matching)."""
    return re.sub(r"[^A-Z0-9]", "", str(value).upper())


def _pick_column(columns: list[str], priority: tuple[str, ...]) -> str | None:
    """Choose the best-matching column name, space/underscore/case-insensitive.

    Tries an exact squashed match against the ranked candidates first, then a
    substring match, so "Security Id" / "SECURITY_ID" / "securityId" all map.
    """
    squashed = {_squash(c): c for c in columns}
    for cand in priority:
        if _squash(cand) in squashed:
            return squashed[_squash(cand)]
    for cand in priority:
        for col in columns:
            if _squash(cand) in _squash(col):
                return col
    return None


def resolve_from_master(master, symbols: list[str], for_ltp: bool = False) -> dict[str, str]:
    """Map NSE tickers to InvestRight security ids from a security-master frame.

    Split out (and pure) so it can be unit-tested without the network. Picks the
    **NSE cash-equity** row for each symbol — never a derivative row that shares
    the same underlying symbol — and prefers an exact ticker match, falling back
    to an alphanumeric-squashed match (so `M&M` matches a stored `M&M`/`MM`).

    Args:
        master: Security-master DataFrame (upper-cased column names).
        symbols: NSE tickers to resolve.
        for_ltp: Return the numeric `exch_security_id` (LTP token) instead of the
            alphanumeric `security_id` (order id).

    Returns:
        Symbol -> id; unresolved symbols are absent (logged).
    """
    columns = list(master.columns)
    symbol_col = _pick_column(columns, _SYMBOL_COL_PRIORITY)
    id_col = _pick_column(columns, _LTP_ID_COL_PRIORITY if for_ltp else _ORDER_ID_COL_PRIORITY)
    if symbol_col is None or id_col is None:
        logger.error(
            "Could not locate symbol/id columns in the security master. "
            "Columns were: %s — run scripts/inspect_security_master.py and extend "
            "the *_COL_PRIORITY lists.", columns,
        )
        return {}

    rows = master
    exch_col = _pick_column(columns, _EXCHANGE_COL_PRIORITY)
    if exch_col is not None:
        rows = rows[rows[exch_col].map(lambda v: "NSE" in _squash(v))]
    series_col = _pick_column(columns, _SERIES_COL_PRIORITY)
    if series_col is not None:
        eq = rows[rows[series_col].map(lambda v: _squash(v) in _EQUITY_SERIES)]
        if not eq.empty:  # only narrow to equity when it doesn't wipe the table
            rows = eq

    exact = rows[symbol_col].astype(str).str.strip().str.upper()
    squashed = rows[symbol_col].map(_squash)
    resolved: dict[str, str] = {}
    for symbol in symbols:
        want = symbol.strip().upper()
        match = rows[exact == want]
        if match.empty:
            match = rows[squashed == _squash(symbol)]
        if match.empty:
            logger.warning("%s not found in the security master (cols: %s/%s)",
                           symbol, symbol_col, id_col)
            continue
        if len(match) > 1:
            logger.warning("%s matched %d security-master rows; taking the first",
                           symbol, len(match))
        resolved[symbol] = str(match.iloc[0][id_col]).strip()
    return resolved


def _store_quotes(quotes: dict[str, dict]) -> None:
    """Fold a quote batch into the live cache.

    Args:
        quotes: Symbol -> {"ltp", "prev_close"}.
    """
    now = time.time()
    for symbol, quote in quotes.items():
        prev = quote.get("prev_close")
        change = round((quote["ltp"] - prev) / prev * 100, 2) if prev else None
        _live[symbol] = {"price": quote["ltp"], "change_pct": change, "ts": now}


async def _poll_investright(state: dict) -> dict[str, dict]:
    """One broker LTP poll (lazy client + id resolution kept across calls).

    Args:
        state: Mutable holder for the client and resolved ids.

    Returns:
        Symbol -> {"ltp", "prev_close"}.
    """
    from app.engine.investright import InvestRightClient, load_access_token

    if "client" not in state:
        state["client"] = InvestRightClient(load_access_token())
        state["ids"] = await resolve_security_ids(list(INSTRUMENTS), for_ltp=True)
        state["by_token"] = {str(t): s for s, t in state["ids"].items()}
    rows = await state["client"].fetch_ltp(
        [{"exchange": "NSE", "token": str(t)} for t in state["ids"].values()]
    )
    quotes: dict[str, dict] = {}
    for row in rows:
        symbol = state["by_token"].get(str(row.get("token")))
        if symbol and row.get("ltp") is not None:
            quotes[symbol] = {"ltp": float(row["ltp"]),
                              "prev_close": float(row["prev_close"]) if row.get("prev_close") else None}
    return quotes


async def run_price_service() -> None:
    """Poll live prices for the universe until cancelled (lifespan task).

    Sleeps through closed markets, tolerates every fetch error (the cache
    simply goes stale and ``get_prices()`` degrades to DELAYED), and never
    raises except on cancellation.
    """
    _status["running"] = True
    ir_state: dict = {}
    logger.info("Live price service started (source=%s)", settings.price_source)
    try:
        while True:
            if not is_market_open():
                _status["live"] = False
                await asyncio.sleep(IDLE_SLEEP_SECONDS)
                continue
            try:
                if settings.price_source == "investright":
                    quotes = await _poll_investright(ir_state)
                else:
                    quotes = await poll_yf_quotes(list(INSTRUMENTS))
                _store_quotes(quotes)
                _status.update(live=bool(quotes), last_poll=time.time(), error=None)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # Includes a missing/expired broker token — stay read-only and idle.
                _status.update(live=False, error=str(exc))
                logger.warning("Live price poll failed: %s", exc)
                ir_state.pop("client", None)
            await asyncio.sleep(settings.yf_poll_seconds)
    except asyncio.CancelledError:
        pass
    finally:
        _status["running"] = False
        client = ir_state.get("client")
        if client is not None:
            await client.close()
        logger.info("Live price service stopped")
