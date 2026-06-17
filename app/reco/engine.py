"""Multi-signal recommendation engine.

Fuses three independent views of each universe symbol into one scored idea:

* **Technical** — the symbol's assigned strategy (ORB / EMA / VWAP) replayed on
  stored candles, blended with EMA trend, RSI, and VWAP distance.
* **News** — aggregate sentiment of recent Indian headlines mentioning the
  symbol (from the news engine, already India-filtered).
* **AI** — an on-demand cited brief (the OpenAI web-search agent on the Markets
  page); surfaced as a slot here, not run in the polling loop to control cost.

The fused score drives direction; **confidence is signal agreement** — when
technical and news point the same way confidence rises, when they conflict the
idea is down-weighted. Every idea is priced off the live LTP (or the last
candle close when delayed), risk-sized with an ATR stop, and capped by the
dashboard's investment hard limit. Decision state (accepted/rejected) comes
from the paper portfolio.
"""

import asyncio
import hashlib
import math
from datetime import datetime, timedelta, timezone

from app.config.instruments import INSTRUMENTS
from app.config.runtime import get_runtime
from app.config.settings import settings
from app.data.live import IST, get_prices
from app.data.models import Candle
from app.data.store import load_candles
from app.data.yf_live import quote_one
from app.news.engine import fetch_news
from app.reco.portfolio import decisions
from app.reco.quant import scan_all
from app.strategies.base import atr, ema, rsi
from app.strategies.intraday import EMA_FAST, EMA_SLOW, build_strategies

MIN_ABS_SCORE = 15  # below this there is no actionable edge — skip the symbol
NEWS_WINDOW_HOURS = 48
RECENT_SIGNAL_BARS = 3  # a strategy signal counts as "live" only this fresh
ATR_STOP_MULT = 1.5
REWARD_RISK = 1.5


def _clamp(value: float, low: float = -1.0, high: float = 1.0) -> float:
    """Clamp a value into a range.

    Args:
        value: The value to clamp.
        low: Lower bound.
        high: Upper bound.

    Returns:
        The value bounded to [low, high].
    """
    return max(low, min(high, value))


def _candles(symbol: str) -> list[Candle]:
    """Load stored candles for a symbol as Candle objects.

    Args:
        symbol: NSE ticker.

    Returns:
        Candle list oldest-first (empty when nothing is stored).
    """
    df = load_candles(symbol, settings.candle_interval)
    if df.empty:
        return []
    return [
        Candle(symbol, ts.to_pydatetime(), float(r.open), float(r.high),
               float(r.low), float(r.close), float(r.volume))
        for ts, r in df.iterrows()
    ]


def _strategy_signal(symbol: str, candles: list[Candle]) -> tuple[float, str]:
    """Replay the symbol's assigned strategy and report a fresh signal, if any.

    Args:
        symbol: NSE ticker.
        candles: Candle history oldest-first.

    Returns:
        (boost, note) where boost is +/-0.6 when the strategy fired within the
        last few bars (sign = direction), else 0.0 with an empty note.
    """
    strategy = build_strategies()[INSTRUMENTS[symbol]["strategy"]]
    last_signal, last_index = None, -1
    for index, candle in enumerate(candles):
        signal = strategy.on_candle(candle)
        if signal:
            last_signal, last_index = signal, index
    if last_signal and last_index >= len(candles) - RECENT_SIGNAL_BARS:
        direction = 1.0 if last_signal.side.value == "BUY" else -1.0
        return 0.6 * direction, last_signal.reason
    return 0.0, ""


def _technical(symbol: str) -> dict:
    """Score a symbol's technical posture in [-100, 100].

    Blends EMA(9/21) trend, RSI(14) momentum, VWAP distance, and a boost when
    the assigned strategy has fired recently.

    Args:
        symbol: NSE ticker.

    Returns:
        {score, label, detail} — neutral (0) when history is too thin.
    """
    candles = _candles(symbol)
    if len(candles) < EMA_SLOW + 2:
        return {"score": 0, "label": "No data", "detail": "Not enough candles stored"}
    closes = [c.close for c in candles]
    fast, slow = ema(closes, EMA_FAST), ema(closes, EMA_SLOW)
    rsi_value = rsi(closes)
    trend = _clamp((fast - slow) / slow / 0.01)
    momentum = _clamp((rsi_value - 50) / 40)
    today = [c for c in candles if c.ts.date() == candles[-1].ts.date()]
    volume = sum(c.volume for c in today)
    vwap_comp = 0.0
    if volume > 0:
        vwap = sum((c.high + c.low + c.close) / 3 * c.volume for c in today) / volume
        vwap_comp = _clamp((closes[-1] - vwap) / vwap / 0.01)
    boost, note = _strategy_signal(symbol, candles)
    score = round(_clamp(0.35 * trend + 0.25 * momentum + 0.20 * vwap_comp + boost) * 100)
    bits = [f"EMA {'9>21' if fast > slow else '9<21'}", f"RSI {rsi_value:.0f}"]
    if note:
        bits.append(note.split(":")[0])
    return {
        "score": score,
        "label": "Bullish" if score > 15 else "Bearish" if score < -15 else "Neutral",
        "detail": ", ".join(bits),
    }


def _news_signal(symbol: str, items: list[dict]) -> dict:
    """Score a symbol from recent news sentiment in [-100, 100].

    Args:
        symbol: NSE ticker.
        items: Output of fetch_news().

    Returns:
        {score, label, detail, headline, source, link, published}.
    """
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=NEWS_WINDOW_HOURS)).isoformat()
    hits = [i for i in items if symbol in i["symbols"] and not i["foreign"] and i["published"] >= cutoff]
    if not hits:
        return {"score": 0, "label": "No news", "detail": "No recent stories",
                "headline": "", "source": "", "link": "", "published": ""}
    net = sum(i["sentiment"] for i in hits)
    score = round(math.tanh(net / 3) * 100)
    top = max(hits, key=lambda i: (abs(i["sentiment"]), i["published"]))
    return {
        "score": score,
        "label": "Bullish" if score > 15 else "Bearish" if score < -15 else "Mixed",
        "detail": f"{len(hits)} stories, net sentiment {net:+d}",
        "headline": top["title"],
        "source": top["source"],
        "link": top["link"],
        "published": top["published"],
    }


def _fuse(technical: dict, news: dict) -> tuple[int, float, bool]:
    """Combine technical and news scores into a final score and confidence.

    Args:
        technical: Output of _technical().
        news: Output of _news_signal().

    Returns:
        (score, confidence, conflicting) — confidence rises with agreement and
        magnitude; conflicting is True when the two signals oppose meaningfully.
    """
    tech, nws = technical["score"], news["score"]
    has_news = news["label"] not in ("No news",)
    score = round(0.6 * tech + 0.4 * nws) if has_news else tech
    agree = has_news and tech * nws > 0 and abs(tech) > 15 and abs(nws) > 15
    conflict = has_news and tech * nws < 0 and abs(tech) > 15 and abs(nws) > 15
    confidence = min(0.95, 0.4 + abs(score) / 200)
    if agree:
        confidence = min(0.97, confidence + 0.15)
    elif conflict:
        confidence = max(0.2, confidence - 0.25)
    return score, round(confidence, 2), conflict


def _size(price: float, stop_distance: float, max_investment: float) -> int:
    """Risk-size a position and cap it by the investment hard limit.

    Args:
        price: Entry price.
        stop_distance: Absolute price distance to the stop.
        max_investment: Hard cap on notional (price * qty).

    Returns:
        Share quantity (0 when even one share breaches the limit).
    """
    risk_qty = math.floor(settings.capital * settings.risk_per_trade_pct / 100 / stop_distance)
    cap_qty = math.floor(max_investment / price)
    return max(0, min(risk_qty, cap_qty))


async def generate_recommendations() -> list[dict]:
    """Produce fused, priced, risk-sized recommendations for the universe.

    Returns:
        Recommendations sorted pending-first then by confidence, each carrying
        its signal breakdown and any saved accept/reject decision.
    """
    runtime = get_runtime()
    mode = runtime.get("reco_mode", "agent")
    decided = decisions()
    max_investment = runtime["max_investment"]
    today = datetime.now(IST).date().isoformat()
    if mode == "quant":
        return await _quant_recommendations(decided, max_investment, today)
    items = await fetch_news()
    prices = get_prices()
    recos: list[dict] = []
    for symbol in INSTRUMENTS:
        technical = _technical(symbol)
        news = _news_signal(symbol, items)
        score, confidence, conflicting = _fuse(technical, news)
        if abs(score) < MIN_ABS_SCORE:
            continue
        quote = prices.get(symbol, {})
        price = quote.get("price")
        candles = _candles(symbol)
        if price is None or not candles:
            continue
        side = "BUY" if score > 0 else "SELL"
        stop_distance = max(atr(candles) * ATR_STOP_MULT, price * 0.01)
        stop = round(price - stop_distance, 2) if side == "BUY" else round(price + stop_distance, 2)
        target = (round(price + stop_distance * REWARD_RISK, 2) if side == "BUY"
                  else round(price - stop_distance * REWARD_RISK, 2))
        rec_id = hashlib.md5(f"{symbol}:{side}:{today}".encode()).hexdigest()[:12]
        decision = decided.get(rec_id, {})
        recos.append({
            "id": rec_id,
            "symbol": symbol,
            "side": side,
            "horizon": "INTRADAY",  # the agent-mode engine is intraday by design
            "score": score,
            "confidence": confidence,
            "conflicting": conflicting,
            "price": round(price, 2),
            "live": quote.get("live", False),
            "change_pct": quote.get("change_pct"),
            "stop": stop,
            "target": target,
            "qty": _size(price, stop_distance, max_investment),
            "sector": INSTRUMENTS[symbol]["sector"],
            "signals": {
                "technical": technical,
                "news": news,
                "ai": None,  # on-demand via the Markets research agent
            },
            "headline": news["headline"],
            "source": news["source"],
            "link": news["link"],
            "published": news["published"],
            "rationale": _rationale(symbol, side, score, technical, news, conflicting),
            "status": decision.get("status", "pending"),
            "decided_qty": decision.get("qty"),
            "decided_at": decision.get("decided_at"),
        })
    recos.sort(key=lambda r: (r["status"] == "pending", r["confidence"], abs(r["score"])), reverse=True)
    return recos


QUANT_TOP_PER_HORIZON = 5  # 5 intraday + 5 delivery = top 10
# stop distance per horizon: (ATR multiple, %-of-price floor)
QUANT_STOPS = {"INTRADAY": (1.0, 0.01), "DELIVERY": (2.0, 0.02)}


async def _quant_recommendations(decided: dict, max_investment: float, today: str) -> list[dict]:
    """Pure-formula top-10: best 5 INTRADAY + best 5 DELIVERY ideas, NSE-wide.

    Scans the full searchable NSE list (not just the trading universe): delivery
    ideas rank by the positional factor composite (vol-adjusted momentum,
    200-DMA, 52-week high, RSI); intraday ideas rank by short-horizon momentum
    (5-day return + RSI). Each idea is priced at the live quote, given an
    ATR-scaled stop sized to its horizon, and a risk-sized qty under the hard
    limit. News and AI play no part.

    Args:
        decided: Saved accept/reject decisions keyed by reco id.
        max_investment: Investment hard limit (₹ notional cap).
        today: ISO date used in the stable reco id.

    Returns:
        Up to 10 recommendations, pending-first then by confidence.
    """
    rows = await scan_all()
    delivery = sorted(
        (r for r in rows if abs(r["delivery_score"]) >= MIN_ABS_SCORE),
        key=lambda r: -abs(r["delivery_score"]),
    )[:QUANT_TOP_PER_HORIZON]
    taken = {r["symbol"] for r in delivery}
    intraday = sorted(
        (r for r in rows if r["symbol"] not in taken and abs(r["intraday_score"]) >= MIN_ABS_SCORE),
        key=lambda r: -abs(r["intraday_score"]),
    )[:QUANT_TOP_PER_HORIZON]

    picks = [("DELIVERY", r) for r in delivery] + [("INTRADAY", r) for r in intraday]
    quotes = await asyncio.gather(*(quote_one(r["symbol"]) for _, r in picks))

    recos: list[dict] = []
    for (horizon, row), quote in zip(picks, quotes):
        score = row[f"{horizon.lower()}_score"]
        detail = row[f"{horizon.lower()}_detail"]
        price = quote["ltp"] if quote else row["close"]
        side = "BUY" if score > 0 else "SELL"
        atr_mult, pct_floor = QUANT_STOPS[horizon]
        stop_distance = max(row["atr"] * atr_mult, price * pct_floor)
        stop = round(price - stop_distance, 2) if side == "BUY" else round(price + stop_distance, 2)
        target = (round(price + stop_distance * REWARD_RISK, 2) if side == "BUY"
                  else round(price - stop_distance * REWARD_RISK, 2))
        rec_id = hashlib.md5(f"{row['symbol']}:{side}:{horizon}:{today}".encode()).hexdigest()[:12]
        decision = decided.get(rec_id, {})
        recos.append({
            "id": rec_id,
            "symbol": row["symbol"],
            "side": side,
            "horizon": horizon,
            "score": score,
            "confidence": min(0.95, 0.4 + abs(score) / 200),
            "conflicting": False,
            "price": round(price, 2),
            "live": quote is not None,
            "change_pct": None,
            "stop": stop,
            "target": target,
            "qty": _size(price, stop_distance, max_investment),
            "sector": INSTRUMENTS.get(row["symbol"], {}).get("sector", "NSE"),
            "signals": {
                "technical": {"score": score, "label": "Bullish" if score > 0 else "Bearish",
                              "detail": detail},
                "news": {"score": 0, "label": "Quant mode",
                         "detail": "News and AI disabled — formula-driven",
                         "headline": "", "source": "", "link": "", "published": ""},
                "ai": None,
            },
            "headline": "",
            "source": "",
            "link": "",
            "published": "",
            "rationale": (
                f"{side} {row['symbol']} ({horizon.lower()}, score {score:+d}). {detail}. "
                f"{row['name']}."
            ),
            "status": decision.get("status", "pending"),
            "decided_qty": decision.get("qty"),
            "decided_at": decision.get("decided_at"),
        })
    recos.sort(key=lambda r: (r["status"] == "pending", r["confidence"], abs(r["score"])), reverse=True)
    return recos


def _rationale(symbol: str, side: str, score: int, technical: dict, news: dict, conflicting: bool) -> str:
    """Compose a one-line human rationale for a recommendation.

    Args:
        symbol: NSE ticker.
        side: BUY or SELL.
        score: Fused score.
        technical: Technical signal dict.
        news: News signal dict.
        conflicting: Whether the signals disagree.

    Returns:
        Plain-English rationale string.
    """
    lead = f"{side} {symbol} (score {score:+d}). Technical: {technical['detail']}."
    if news["label"] not in ("No news",):
        lead += f" News: {news['detail']}."
    if conflicting:
        lead += " Signals disagree — sized cautiously, treat as low-conviction."
    return lead
