"""News monitoring agent — free RSS feeds, no API keys required.

Continuously pulls Indian financial news from public RSS feeds, scores each
headline for sentiment and symbol relevance, surfaces "what the billionaires
are saying", and converts strong news signals into risk-sized buy/sell
recommendations the user can accept, modify, or reject from the dashboard.

All state is in-memory (news cache) + one JSON file (recommendation decisions)
so the whole thing works offline-friendly and keyless.
"""

import asyncio
import hashlib
import json
import re
import time as time_mod
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape

import httpx

# All-Indian sources. Google News feeds use the India edition (hl=en-IN, gl=IN)
# so results are region-locked without any API key.
FEEDS = [
    ("Economic Times", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
    ("ET Stocks", "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms"),
    ("Moneycontrol", "https://www.moneycontrol.com/rss/marketreports.xml"),
    ("Moneycontrol Buzz", "https://www.moneycontrol.com/rss/buzzingstocks.xml"),
    ("Livemint", "https://www.livemint.com/rss/markets"),
    ("Business Standard", "https://www.business-standard.com/rss/markets-106.rss"),
    ("Google News IN", "https://news.google.com/rss/search?q=nifty+OR+sensex+OR+NSE+stocks&hl=en-IN&gl=IN&ceid=IN:en"),
    ("Google News IN", "https://news.google.com/rss/search?q=RBI+OR+rupee+OR+%22dalal+street%22+OR+%22indian+stocks%22&hl=en-IN&gl=IN&ceid=IN:en"),
]

GDELT_URL = (
    "https://api.gdeltproject.org/api/v2/doc/doc"
    "?query=(nifty%20OR%20sensex%20OR%20%22stock%20market%22)%20sourcecountry:IN"
    "&mode=artlist&format=json&maxrecords=30&timespan=24h"
)

# Symbol aliases for matching headlines to the instrument universe.
SYMBOL_ALIASES: dict[str, list[str]] = {
    "RELIANCE": ["reliance", "ril ", "jio"],
    "HDFCBANK": ["hdfc bank"],
    "ICICIBANK": ["icici bank", "icici"],
    "SBIN": ["sbi", "state bank"],
    "INFY": ["infosys"],
    "TCS": ["tcs", "tata consultancy"],
    "ONGC": ["ongc", "oil and natural gas"],
    "TATASTEEL": ["tata steel"],
    "M&M": ["mahindra & mahindra", "m&m"],
    "SUNPHARMA": ["sun pharma"],
}

BILLIONAIRES = [
    "mukesh ambani", "ambani", "gautam adani", "adani", "warren buffett",
    "buffett", "elon musk", "rakesh jhunjhunwala", "jhunjhunwala",
    "radhakishan damani", "damani", "ray dalio", "uday kotak",
    "narayana murthy", "jeff bezos", "bill gates", "raamdeo agrawal",
    "vijay kedia", "sunil mittal", "kumar birla", "azim premji",
    "michael burry", "george soros", "charlie munger", "cathie wood",
    "jamie dimon", "nithin kamath",
]

POSITIVE_WORDS = [
    "surge", "rally", "rallies", "jump", "gains", "gain", "soar", "record high",
    "all-time high", "upgrade", "upgraded", "outperform", "buy rating", "bullish",
    "beats", "beat estimates", "strong", "wins", "order win", "expansion",
    "growth", "profit rises", "profit jumps", "dividend", "buyback", "breakout",
    "upbeat", "boost", "top pick", "accumulate", "rebound", "recovers",
]

NEGATIVE_WORDS = [
    "fall", "falls", "drop", "drops", "slump", "plunge", "plunges", "crash",
    "sink", "sinks", "tumble", "downgrade", "downgraded", "underperform",
    "sell rating", "bearish", "misses", "missed estimates", "weak", "probe",
    "investigation", "fraud", "fine", "penalty", "layoff", "cuts", "loss widens",
    "profit falls", "profit drops", "selloff", "sell-off", "pressure", "warns",
    "lawsuit", "default", "downturn", "correction",
]

INDIA_MARKET_HINTS = [
    "nifty", "sensex", "nse", "bse", "india", "indian", "rupee", "rbi", "sebi",
    "dalal street", "fii", "dii",
] + [a for aliases in SYMBOL_ALIASES.values() for a in aliases]

# Category buckets, checked in order — first match wins, default "Markets".
CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("IPO & Deals", ["ipo", "listing", "merger", "acquisition", "stake sale", "stake buy",
                     "fundraise", "funding round", "delisting", "open offer", "block deal"]),
    ("Earnings", ["q1 results", "q2 results", "q3 results", "q4 results", "quarterly results",
                  "net profit", "earnings", "revenue rises", "revenue falls", "profit rises",
                  "profit falls", "results today", "results preview"]),
    ("Commodities", ["gold", "silver", "crude", "oil price", "brent", "copper", "commodity",
                     "natural gas", "metal prices"]),
    ("Currency", ["rupee", "forex", "usd/inr", "dollar index", "currency", "exchange rate"]),
    ("Economy & Policy", ["rbi", "sebi", "gdp", "inflation", "monetary policy", "repo rate",
                          "budget", "fiscal", "tax", "tariff", "trade deal", "government",
                          "ministry", "regulation", "policy"]),
    ("Stocks", ["share", "shares", "stock", "stocks", "52-week", "buyback", "dividend",
                "brokerage", "target price", "upgrade", "downgrade", "multibagger"]),
]


def _categorize(text: str) -> str:
    """Assign one news category from CATEGORY_RULES (first match wins).

    Args:
        text: Lower-cased headline + description.

    Returns:
        Category name; "Markets" when nothing matches.
    """
    for name, keywords in CATEGORY_RULES:
        if any(k in text for k in keywords):
            return name
    return "Markets"


# Stories dominated by foreign markets are dropped unless they also touch India.
FOREIGN_HINTS = [
    "kospi", "nasdaq", "dow jones", "s&p 500", "wall street", "nikkei",
    "hang seng", "ftse", "federal reserve", "us stocks", "u.s. stocks",
    "china stocks", "europe stocks", "shanghai composite", "treasury yields",
    "spacex", "tokyo stocks", "seoul", "european markets", "bank of canada",
    "bank of england", "european central bank", "fomc", "jerome powell",
    "bank of japan", "openai",
]

NEWS_TTL_SECONDS = 300

_cache: dict = {"ts": 0.0, "items": []}
_lock = asyncio.Lock()
_TAG_RE = re.compile(r"<[^>]+>")


def _clean(text: str) -> str:
    """Strip HTML tags and collapse whitespace in an RSS title/description.

    Args:
        text: Raw RSS text, possibly containing HTML.

    Returns:
        Plain, single-spaced text.
    """
    return re.sub(r"\s+", " ", _TAG_RE.sub(" ", unescape(unescape(text or "")))).strip()


def _score_sentiment(text: str) -> int:
    """Score a headline by counting positive vs negative finance keywords.

    Args:
        text: Lower-cased headline + description.

    Returns:
        Integer sentiment: >0 bullish, <0 bearish, 0 neutral.
    """
    return sum(w in text for w in POSITIVE_WORDS) - sum(w in text for w in NEGATIVE_WORDS)


def _match_symbols(text: str) -> list[str]:
    """Find instrument-universe symbols mentioned in a headline.

    Args:
        text: Lower-cased headline + description.

    Returns:
        List of matched NSE symbols (possibly empty).
    """
    return [sym for sym, aliases in SYMBOL_ALIASES.items() if any(a in text for a in aliases)]


def _parse_feed(source: str, xml_text: str) -> list[dict]:
    """Parse one RSS feed into normalized news items.

    Args:
        source: Human-readable feed name.
        xml_text: Raw RSS XML.

    Returns:
        List of news item dicts (id, source, title, summary, link, published,
        sentiment, symbols, billionaires, india_relevance).
    """
    items = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items
    for node in root.iter("item"):
        title = _clean(node.findtext("title", ""))
        if not title:
            continue
        summary = _clean(node.findtext("description", ""))[:280]
        link = (node.findtext("link") or "").strip()
        pub_raw = node.findtext("pubDate", "")
        try:
            published = parsedate_to_datetime(pub_raw).astimezone(timezone.utc).isoformat()
        except (TypeError, ValueError):
            published = datetime.now(timezone.utc).isoformat()
        text = f"{title} {summary}".lower()
        billionaires = [b for b in BILLIONAIRES if b in text]
        items.append({
            "id": hashlib.md5(title.encode()).hexdigest()[:12],
            "source": _clean(node.findtext("source", "")) or source,
            "title": title,
            "summary": summary,
            "link": link,
            "published": published,
            "sentiment": _score_sentiment(text),
            "symbols": _match_symbols(text),
            "billionaires": billionaires,
            "india_relevance": sum(h in text for h in INDIA_MARKET_HINTS),
            "foreign": any(h in text for h in FOREIGN_HINTS),
            "category": _categorize(text),
        })
    return items


def _parse_gdelt(payload: str) -> list[dict]:
    """Parse a GDELT DOC 2.0 artlist response into normalized news items.

    Args:
        payload: Raw JSON text from the GDELT DOC API.

    Returns:
        News items in the same shape as _parse_feed() output.
    """
    items = []
    try:
        articles = json.loads(payload).get("articles", [])
    except (json.JSONDecodeError, AttributeError):
        return items
    for art in articles:
        title = _clean(art.get("title", ""))
        if not title:
            continue
        try:  # seendate looks like "20260610T120000Z"
            published = datetime.strptime(art["seendate"], "%Y%m%dT%H%M%SZ").replace(
                tzinfo=timezone.utc).isoformat()
        except (KeyError, ValueError):
            published = datetime.now(timezone.utc).isoformat()
        text = title.lower()
        items.append({
            "id": hashlib.md5(title.encode()).hexdigest()[:12],
            "source": f"GDELT · {art.get('domain', 'news')}",
            "title": title,
            "summary": "",
            "link": art.get("url", ""),
            "published": published,
            "sentiment": _score_sentiment(text),
            "symbols": _match_symbols(text),
            "billionaires": [b for b in BILLIONAIRES if b in text],
            "india_relevance": sum(h in text for h in INDIA_MARKET_HINTS) + 1,  # sourcecountry:IN
            "foreign": any(h in text for h in FOREIGN_HINTS),
            "category": _categorize(text),
        })
    return items


async def fetch_news(force: bool = False) -> list[dict]:
    """Fetch and cache news from all RSS feeds (5-minute TTL).

    Args:
        force: Bypass the cache and refresh now.

    Returns:
        Deduplicated news items sorted newest-first.
    """
    async with _lock:
        if not force and time_mod.time() - _cache["ts"] < NEWS_TTL_SECONDS and _cache["items"]:
            return _cache["items"]
        async with httpx.AsyncClient(
            timeout=8.0, follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        ) as client:
            responses = await asyncio.gather(
                *(client.get(url) for _, url in FEEDS),
                client.get(GDELT_URL),
                return_exceptions=True,
            )
        seen: set[str] = set()
        items: list[dict] = []
        parsed_batches = [
            (source, _parse_feed(source, resp.text))
            for (source, _), resp in zip(FEEDS, responses)
            if not isinstance(resp, Exception) and resp.status_code == 200
        ]
        gdelt_resp = responses[-1]
        if not isinstance(gdelt_resp, Exception) and gdelt_resp.status_code == 200:
            parsed_batches.append(("GDELT", _parse_gdelt(gdelt_resp.text)))
        for feed_name, batch in parsed_batches:
            # Aggregators (Google News) must show an explicit India angle;
            # Indian outlets only need to not be foreign-market stories.
            strict = feed_name.startswith("Google News")
            for item in batch:
                if item["foreign"] and item["india_relevance"] == 0:
                    continue
                if strict and item["india_relevance"] == 0:
                    continue
                if item["id"] not in seen:
                    seen.add(item["id"])
                    items.append(item)
        items.sort(key=lambda i: i["published"], reverse=True)
        if items:  # keep last good cache on total failure
            _cache.update(ts=time_mod.time(), items=items)
        return _cache["items"]


def billionaire_news(items: list[dict]) -> list[dict]:
    """Filter news to billionaire/marquee-investor mentions, most relevant first.

    Args:
        items: Output of fetch_news().

    Returns:
        Items mentioning tracked billionaires, sorted by India-market relevance.
    """
    hits = [i for i in items if i["billionaires"]]
    hits.sort(key=lambda i: (i["india_relevance"], i["published"]), reverse=True)
    return hits


