---
name: news-agents
description: How the news/web-search agent fleet works (Indian RSS, Google News India, GDELT, OpenAI web_search), which endpoints expose them, and how to add a new agent. Use when working on news monitoring, billionaire watch, recommendations, or symbol research in this project.
---

# News & Web-Search Agent Fleet

All news features work with **zero API keys**. The OpenAI key (optional, from
`.env`) only upgrades on-demand research with an AI-written, cited brief.
InvestRight credentials are never required for the website — they only matter
for `scripts/collect_live.py`.

## The four agents (`app/news/`)

| Agent | Key | What it does |
|---|---|---|
| Indian RSS Monitor | none | `engine.py FEEDS`: Economic Times, ET Stocks, Moneycontrol x2, Livemint, Business Standard. Async fetch, 5-min TTL cache. |
| Google News India | none | Two India-edition feeds (`hl=en-IN&gl=IN&ceid=IN:en`): business topic + `nifty OR sensex OR NSE` search. Also powers per-symbol search in `research.py` (`GOOGLE_NEWS_SEARCH`). |
| GDELT DOC 2.0 | none | `GDELT_URL` — JSON artlist, `sourcecountry:IN`, 24h window, merged into the same item shape via `_parse_gdelt()`. |
| OpenAI Web Search | `OPENAI_API_KEY` | `research.py _openai_brief()` — Responses API with the built-in `web_search` tool. Returns markdown + `url_citation` annotations. Billed per call (~$10/1k), so it runs **only on user click**, never in a polling loop. Falls back to headlines-only on any failure. |

## India-only guarantee

`_parse_feed()` tags every item with `india_relevance` (INDIA_MARKET_HINTS count)
and `foreign` (FOREIGN_HINTS — kospi/nasdaq/wall street/etc.). `fetch_news()`
drops `foreign and india_relevance == 0`; `generate_recommendations()` drops
all `foreign` items plus anything older than 48h.

## Endpoints (`app/api/main.py`)

- `GET /news`, `GET /news/billionaires`, `GET /news/agents`
- `GET /recommendations`, `POST /recommendations/{id}` `{action, qty}`
- `POST /research/{symbol}` → `{symbol, agent, summary, citations, headlines}`

Frontend: `useNews/useBillionaireNews/useNewsAgents/useRecommendations/
useDecideRecommendation/useResearch` in `frontend/src/api.ts`; UI in
`pages/News.tsx`, `pages/AgentDesk.tsx`, `components/ResearchPanel.tsx`.

## Adding a new agent

1. Keyless feed → append to `FEEDS` (RSS) or add a `_parse_*` + one `client.get`
   in `fetch_news()` (JSON APIs). Emit the standard item dict (see `_parse_feed`).
2. Keyed search/research → add to `research.py`, instantiate the client only
   when its key exists, always degrade gracefully (return `None`/`[]`).
3. Register it in `available_agents()` so it shows on the News page agent strip.

## Rejected options (researched June 2026)

- **DuckDuckGo HTML scraping** — keyless but unofficial; breaks on CAPTCHA under load.
- **Tavily** (1k free searches/mo) / **Brave** ($5 credit/mo, no free tier) — decent
  APIs but require new accounts/keys; against the keyless-first constraint.
- **NewsAPI/Marketaux/Finnhub** — key-gated free tiers, weaker India coverage.
