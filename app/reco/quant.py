"""Pure-formula (quant) scoring on daily history — no news, no AI.

Encodes the factors with the strongest published evidence for Indian equities:

* **Momentum** — 6-month and 12-1-month price return, volatility-adjusted.
  This mirrors the NSE Nifty200 Momentum 30 index methodology; momentum is the
  best-documented factor premium in India.
* **Trend** — distance from the 200-DMA (long signals above, short below).
* **52-week-high proximity** — stocks near their 52-week high tend to keep
  outperforming (George & Hwang); deep-below-high stocks score negative.
* **RSI(14)** — a small momentum confirmation, never the driver.

Daily candles come from yfinance, stored in the same Parquet store under the
"1d" interval and refreshed when stale.
"""

import asyncio
import logging
import math
import statistics
import time
from datetime import timedelta

import pandas as pd
import yfinance as yf

from app.data.fetcher import fetch_history
from app.data.store import load_candles, save_candles
from app.strategies.base import rsi

logger = logging.getLogger(__name__)

DAILY_INTERVAL = "1d"
DAILY_LOOKBACK_DAYS = 400  # calendar days -> ~270 trading days
STALE_AFTER_DAYS = 3
# When today's bar is missing during a weekday session, refresh at most this
# often (daily bars don't move fast; the chart refetches every ~30s).
DAILY_REFRESH_THROTTLE_SECONDS = 300.0
_daily_refresh: dict[str, float] = {}

W_MOMENTUM, W_TREND, W_HIGH52, W_RSI = 0.40, 0.25, 0.20, 0.15
MIN_BARS = 210  # need a meaningful 200-DMA


def _clamp(value: float, low: float = -1.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _missing_today_bar(df: pd.DataFrame) -> bool:
    """True when a weekday session has opened but we hold no bar for today.

    Lets the daily chart show today's (forming or final) candle without
    refetching pointlessly on weekends / before the open.
    """
    from app.config.settings import settings  # local import: avoid a cycle

    last = df.index[-1]
    now = pd.Timestamp.now(tz=last.tz)
    return last.date() < now.date() and now.weekday() < 5 and now.time() >= settings.market_open


async def daily_history(symbol: str) -> pd.DataFrame:
    """Daily candles for a symbol, backfilled/refreshed from yfinance when stale.

    Refreshes when the store is empty, the latest bar is >3 days old, or today's
    weekday session bar is missing (throttled so repeated chart polls don't spam
    yfinance). Upserts are idempotent, so older history is preserved.

    Args:
        symbol: NSE ticker without suffix.

    Returns:
        Daily OHLCV DataFrame (may be empty when yfinance has nothing).
    """
    df = load_candles(symbol, DAILY_INTERVAL)
    if df.empty:
        stale = True
    elif pd.Timestamp.now(tz=df.index.tz) - df.index[-1] > timedelta(days=STALE_AFTER_DAYS):
        stale = True
    elif _missing_today_bar(df):
        stale = time.time() - _daily_refresh.get(symbol, 0.0) >= DAILY_REFRESH_THROTTLE_SECONDS
    else:
        stale = False
    if stale:
        _daily_refresh[symbol] = time.time()
        fetched = await fetch_history([symbol], DAILY_INTERVAL, DAILY_LOOKBACK_DAYS)
        if symbol in fetched:
            save_candles(symbol, DAILY_INTERVAL, fetched[symbol])
            df = load_candles(symbol, DAILY_INTERVAL)
    return df


def score_closes(closes: list[float]) -> dict:
    """Score a daily close series with the factor composite in [-100, 100].

    Args:
        closes: Daily closes oldest-first (>= MIN_BARS entries).

    Returns:
        {score, label, detail, components} — same shape the reco engine uses
        for its technical slot, so the dashboard renders it unchanged.
    """
    if len(closes) < MIN_BARS:
        return {
            "score": 0,
            "label": "No data",
            "detail": f"Need {MIN_BARS}+ daily bars, have {len(closes)}",
            "components": {},
        }
    last = closes[-1]

    # volatility-adjusted momentum (6m and 12-1m), Nifty200-Momentum-30 style
    mom6 = last / closes[-126] - 1 if len(closes) >= 126 else 0.0
    mom12_1 = (closes[-21] / closes[-252] - 1) if len(closes) >= 252 else mom6
    returns = [closes[i] / closes[i - 1] - 1 for i in range(len(closes) - 252, len(closes))
               if i > 0]
    vol = statistics.stdev(returns) * math.sqrt(252) if len(returns) > 30 else 0.25
    vol = max(vol, 0.05)
    momentum = _clamp(math.tanh((0.5 * mom6 + 0.5 * mom12_1) / vol))

    # trend: distance from the 200-DMA, saturating at +/-10%
    sma200 = sum(closes[-200:]) / 200
    trend = _clamp((last - sma200) / sma200 / 0.10)

    # 52-week-high proximity: at the high -> +1, 10%+ below -> negative
    high52 = max(closes[-252:])
    high_prox = _clamp((last / high52 - 0.90) / 0.10)

    # RSI(14) confirmation
    rsi_value = rsi(closes, 14)
    rsi_comp = _clamp((rsi_value - 50) / 30)

    score = round(
        _clamp(W_MOMENTUM * momentum + W_TREND * trend + W_HIGH52 * high_prox + W_RSI * rsi_comp)
        * 100
    )
    detail = (
        f"6m {mom6 * 100:+.1f}%, 12-1m {mom12_1 * 100:+.1f}%, "
        f"{'above' if last > sma200 else 'below'} 200DMA "
        f"({(last / sma200 - 1) * 100:+.1f}%), "
        f"{(1 - last / high52) * 100:.1f}% off 52w high, RSI {rsi_value:.0f}"
    )
    return {
        "score": score,
        "label": "Bullish" if score > 15 else "Bearish" if score < -15 else "Neutral",
        "detail": detail,
        "components": {
            "momentum_6m_pct": round(mom6 * 100, 1),
            "momentum_12_1_pct": round(mom12_1 * 100, 1),
            "above_200dma": last > sma200,
            "dist_200dma_pct": round((last / sma200 - 1) * 100, 1),
            "pct_off_52w_high": round((1 - last / high52) * 100, 1),
            "rsi14": round(rsi_value, 1),
            "ann_volatility_pct": round(vol * 100, 1),
        },
    }


async def quant_score(symbol: str) -> dict:
    """Factor-composite score for one symbol from stored/refreshed daily data."""
    df = await daily_history(symbol)
    if df.empty:
        return {"score": 0, "label": "No data", "detail": "No daily history", "components": {}}
    return score_closes([float(c) for c in df["close"]])


# ---- NSE-wide scan: powers quant-mode recommendations (intraday + delivery) ----

SCAN_TTL_SECONDS = 3600
_scan_cache: dict = {"ts": 0.0, "rows": []}


def _bulk_daily(symbols: list[str]) -> dict[str, dict[str, list[float]]]:
    """One bulk yfinance download -> symbol -> {highs, lows, closes} (blocking)."""
    df = yf.download(
        [f"{s}.NS" for s in symbols],
        period=f"{DAILY_LOOKBACK_DAYS}d",
        interval="1d",
        progress=False,
        auto_adjust=False,
        group_by="ticker",
        threads=True,
    )
    out: dict[str, dict[str, list[float]]] = {}
    for symbol in symbols:
        try:
            sub = df[f"{symbol}.NS"][["High", "Low", "Close"]].dropna()
        except KeyError:
            continue
        if len(sub):
            out[symbol] = {
                "highs": [float(v) for v in sub["High"]],
                "lows": [float(v) for v in sub["Low"]],
                "closes": [float(v) for v in sub["Close"]],
            }
    return out


def _atr14(highs: list[float], lows: list[float], closes: list[float]) -> float:
    """Simple 14-day ATR (mean of the last 14 true ranges)."""
    trs = [
        max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        for i in range(max(1, len(closes) - 14), len(closes))
    ]
    return sum(trs) / len(trs) if trs else 0.0


def intraday_score(closes: list[float]) -> tuple[int, str]:
    """Short-horizon momentum score in [-100, 100] for intraday ideas.

    Blends the 5-day return (does the stock have a move going right now?) with
    RSI(14) momentum. Positional factors (6m/12m) deliberately excluded — this
    is about today's continuation, not the long trend.

    Args:
        closes: Daily closes oldest-first.

    Returns:
        (score, detail).
    """
    if len(closes) < 30:
        return 0, "not enough history"
    ret5 = closes[-1] / closes[-6] - 1
    rsi_value = rsi(closes, 14)
    score = round(
        _clamp(0.6 * math.tanh(ret5 * 15) + 0.4 * _clamp((rsi_value - 50) / 30)) * 100
    )
    return score, f"5d {ret5 * 100:+.1f}%, RSI {rsi_value:.0f}"


async def scan_all(refresh: bool = False) -> list[dict]:
    """Score the full searchable NSE list for BOTH horizons, cached for an hour.

    Returns:
        Rows of {symbol, name, close, atr, delivery_score, delivery_detail,
        intraday_score, intraday_detail} for every symbol with enough history.
    """
    from app.data.symbols import NSE_SYMBOLS  # local import: avoid cycles

    if not refresh and _scan_cache["rows"] and time.time() - _scan_cache["ts"] < SCAN_TTL_SECONDS:
        return _scan_cache["rows"]
    names = dict(NSE_SYMBOLS)
    data = await asyncio.to_thread(_bulk_daily, list(names))
    rows = []
    for symbol, d in data.items():
        delivery = score_closes(d["closes"])
        if delivery["label"] == "No data":
            continue
        iscore, idetail = intraday_score(d["closes"])
        rows.append({
            "symbol": symbol,
            "name": names.get(symbol, symbol),
            "close": d["closes"][-1],
            "atr": _atr14(d["highs"], d["lows"], d["closes"]),
            "delivery_score": delivery["score"],
            "delivery_detail": delivery["detail"],
            "intraday_score": iscore,
            "intraday_detail": idetail,
        })
    _scan_cache["rows"], _scan_cache["ts"] = rows, time.time()
    return rows
