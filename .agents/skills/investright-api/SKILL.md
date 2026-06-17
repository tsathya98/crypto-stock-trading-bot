---
name: investright-api
description: How to authenticate with and call the HDFC Securities InvestRight Open API (auth flow, LTP quotes, security master, orders) and where the trading-bot integrates it. Use whenever working with InvestRight endpoints, broker auth, live price collection, or order placement in this project.
---

# InvestRight Open API (HDFC Securities)

Authoritative reference distilled from the official docs (developer.hdfcsec.com/ir-docs),
which are JS-rendered and unreadable by plain fetchers. Raw scraped pages live in
`reference/ir-docs/` (regenerate with `python scripts/scrape_ir_docs.py` — it uses
headless Playwright with a realistic user-agent because the portal blocks bots).

## Ground rules (apply to every request)

- Base URL: `https://developer.hdfcsec.com/oapi/v1`
- `api_key` goes in the **query string** of every call.
- A browser-style `User-Agent` header is **mandatory** — requests without one fail.
- Authenticated endpoints take the raw access token in the `Authorization` header
  (no `Bearer ` prefix).
- App registration (portal → My Apps) whitelists a **static IP**; calls from another
  IP fail. Current IP: `Invoke-RestMethod "https://api.ipify.org"`; update on the portal
  when it changes (home connections rotate).
- Standard HTTP status codes: 400 malformed, 401 bad/missing token, 403 refused
  (often IP mismatch), 422 unprocessable, 5xx server.
- Credentials live in `.env`: `INVESTRIGHT_API_KEY`, `INVESTRIGHT_API_SECRET`,
  `INVESTRIGHT_REDIRECT_URL` (must byte-match the registered one).

## Authentication flow (5 steps, all implemented in `app/engine/investright.py`)

| # | Step | Endpoint | In | Out |
|---|------|----------|----|----|
| 1 | Token ID | `GET /login?api_key=` | — | `{"tokenId"}` |
| 2 | Login | `POST /login/validate?api_key=&token_id=` | body `{"username","password"}` | `{"loginId","twofa":{"questions":[...]},"twoFAEnabled"}` — triggers OTP to email/mobile |
| 3 | Validate 2FA | `POST /twofa/validate?api_key=&token_id=` | body `{"answer":"<OTP>"}` | `{"requestToken","authorised":false}` |
| 4 | Authorise | `GET /authorise?api_key=&token_id=&consent=true&request_token=` | — | `{"callbackUrl","requestToken"}` (use this newer requestToken) |
| 5 | Access token | `POST /access-token?api_key=&request_token=` | body `{"apiSecret":"<secret>"}` | `{"accessToken":"<JWT>"}` |

Operational facts:
- Steps 2–3 need the human (password + OTP) → interactive script
  `python scripts/ir_login.py`. Never automate or store the password.
- The access token is cached at `data/ir_token.json` (`load_access_token()` /
  `save_access_token()` in `app/engine/investright.py`). Broker sessions expire
  **daily** — when calls start returning 401, re-run `ir_login.py`.

## Market data

### Security master (symbol → security_id)
`GET /security-master?api_key=` → CSV download. Loaded by
`InvestRightClient.security_master()` into a DataFrame with upper-cased columns.
`scripts/collect_live.py::resolve_security_ids()` maps NSE tickers to ids and
prints the actual column layout if it ever changes.

### Fetch LTP (the only price endpoint — there is NO historical data API)
`PUT /fetch-ltp?api_key=` with `Authorization` header and body:

```json
{"data": [{"exchange": "NSE", "token": "2885"}, {"exchange": "BSE", "token": "542809"}]}
```

Response rows: `{"exchange","token","ltp","prev_close"}` under `"data"`, plus
`"meta":{"statusCode"}`. Note the unusual **PUT** method.

**Historical data does not exist on this API.** Backfill comes from yfinance
(`app/data/fetcher.py`); intraday InvestRight-native candles are built by polling
LTP via `app/data/collector.py` (`python scripts/collect_live.py` during market
hours). Collector candles have `volume=0` — VWAP-based logic stays inert on them.

## Orders (live phase — wired in `InvestRightClient.place_order`, not yet driven by the engine)

`POST /orders/regular?api_key=` with `Authorization` header. Equity body:

```json
{
  "exchange": "NSE", "security_id": "<from security master>",
  "instrument_segment": "EQUITY", "transaction_type": "Buy",
  "product": "INTRADAY", "order_type": "MARKET",
  "price": 0, "trigger_price": 0, "quantity": 1,
  "disclosed_quantity": 0, "validity": "DAY", "amo": false
}
```

- `transaction_type`: `Buy` / `Sell` (capitalised as in docs)
- `order_type`: `MARKET`, `LIMIT`, `SL`, `SL-M` (price required for LIMIT/SL; trigger_price for SL/SL-M)
- `product`: `INTRADAY` (auto square-off), `DELIVERY`, `OVERNIGHT`, `MTF`, `COLL-SELL`, `ENCASH`
- `validity`: `DAY`, `IOC`, `GTD`
- Success: `{"status":"success","data":{"order_id":"..."}}`
- Related endpoints (same auth pattern, see `reference/ir-docs/`): `modify_order`,
  `cancel_order`, `order_status`, `single_order`, `trade_book`, `holdings`,
  `overall_position`, `funds_and_margins`, `user_profile`.

## Project integration map

| Concern | File |
|---|---|
| API client (auth, LTP, master, orders) | `app/engine/investright.py` |
| Daily interactive login | `scripts/ir_login.py` |
| Live candle collection (LTP → 5m OHLC → Parquet store) | `scripts/collect_live.py`, `app/data/collector.py` |
| Token cache | `data/ir_token.json` |
| Mocked-response tests (documented formats) | `tests/engine/test_investright.py` |

## Debugging checklist

1. 401 → token expired (daily): re-run `scripts/ir_login.py`.
2. 403 → usually IP mismatch with the registered static IP; check current IP and update the portal app.
3. Non-JSON / HTML error pages → WAF block; confirm the `User-Agent` header is set (the client sets it globally).
4. Endpoint behaviour differs from this skill → re-scrape (`python scripts/scrape_ir_docs.py`) and diff `reference/ir-docs/`; the docs are the source of truth, then update `app/engine/investright.py` and this skill together.
