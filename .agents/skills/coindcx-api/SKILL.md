---
name: coindcx-api
description: How to authenticate with and call the CoinDCX exchange API (HMAC-SHA256 signing, public market data, balances, spot orders) and where this crypto bot integrates it. Use whenever working with CoinDCX endpoints, request signing, the candles feed, balances, or order placement in this project.
---

# CoinDCX API

Authoritative reference distilled from the official docs at **https://docs.coindcx.com**
(the GitHub-hosted "Open API" reference linked from the API Dashboard). CoinDCX is a
FIU-IND-registered Indian exchange; this bot uses it for spot crypto only.

## Ground rules (apply to every request)

- **Two hosts:**
  - `https://api.coindcx.com` — the exchange API (tickers, markets, balances, orders).
  - `https://public.coindcx.com` — the public market-data host (candles).
- **Signing (private endpoints only):** HMAC-SHA256 over the **exact JSON body string**
  you send, keyed by the API **secret**, hex digest. Three headers:
  - `X-AUTH-APIKEY: <api key>`
  - `X-AUTH-SIGNATURE: <hex hmac of the body>`
  - `Content-Type: application/json`
- **Timestamp:** every private body must include `"timestamp"` = **milliseconds** since
  epoch (`int(time.time() * 1000)`). The server rejects stale/early timestamps.
- **Method:** all private endpoints are **POST** (even "read" ones like balances).
- **No withdrawal endpoint exists** in the trading API — a leaked key can place/cancel
  orders but can NEVER move funds off the exchange. (Create the key with withdrawal
  permission off anyway; the dashboard shows only: Place Limit/Market Orders, Funds
  Balance, Account Details.)
- **IP binding is optional** (unlike SEBI's static-IP rule for stocks). Leave it off for
  a dynamic home IP; bind it only on a fixed-IP VPS.
- **Rate limits** apply per route (low hundreds/min). The bot opens a fresh client per
  call and polls modestly; don't tighten loops below a few seconds per symbol.
- **Credentials** live in `.env`: `COINDCX_API_KEY`, `COINDCX_API_SECRET`.

## Signing (implemented in `app/engine/coindcx.py::CoinDCXClient._private`)

```python
import hashlib, hmac, json, time
body = {"timestamp": int(time.time() * 1000)}              # plus any params
raw  = json.dumps(body, separators=(",", ":"))            # sign the EXACT bytes you send
sig  = hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
headers = {"Content-Type": "application/json",
           "X-AUTH-APIKEY": api_key, "X-AUTH-SIGNATURE": sig}
# POST raw as the body (content=raw), NOT a re-serialized dict — the signature must
# match the bytes on the wire.
```

The single non-obvious rule: **sign and send the same byte string.** Re-serializing the
dict for the request (different key order/whitespace) breaks the signature.

## Public market data (no auth)

### Markets (`GET https://api.coindcx.com/exchange/v1/markets_details`)
Returns one row per tradable pair. Fields the bot uses:
- `coindcx_name` — the **market symbol** for orders/ticker, e.g. `"BTCINR"`.
- `pair` — the **candles code** for the public-data host, e.g. `"I-BTC_INR"` (INR
  markets) or `"B-BTC_USDT"` (USDT markets). **Not the same as `coindcx_name`.**
- `base_currency_short_name` — the **pay-with / settlement** currency (INR or USDT).
  `target_currency_short_name` — the **coin** being traded (BTC). ⚠️ CoinDCX's "base"
  is the settlement currency — the **reverse** of the usual base/quote convention.
  Filter markets by quote on `base_currency_short_name`.
- `min_quantity` (min coin amount), `min_notional` (min order **value** in the quote ccy
  — e.g. ₹100 for BTCINR), `status` (`active`), precision fields.

### Ticker (`GET https://api.coindcx.com/exchange/ticker`)
Returns a list of all markets. Each row: `market` (= `coindcx_name`), `last_price`,
`bid`, `ask`, `high`, `low`, `volume`, `change_24_hour`, `timestamp`. The client filters
by `market` to return one row.

### Candles (`GET https://public.coindcx.com/market_data/candles`)
Query: `pair` (the `pair` code, NOT the market symbol), `interval`
(`1m,5m,15m,30m,1h,4h,1d,1w,1M`), `limit`. Returns `{open,high,low,close,volume,time}`
rows **newest-first** — `client.candles()` reverses them to **oldest-first** so the
indicator helpers (`ema`/`rsi`) read them correctly.

> **Market vs pair gotcha:** orders and ticker take `coindcx_name` (`BTCINR`); candles
> take `pair` (`I-BTC_INR`). `mcp_server._pair_for()` resolves one to the other via a
> cached `markets_details` lookup. If a symbol "isn't found" for candles, it's almost
> always the market/pair mix-up.

## Private endpoints (signed; in `app/engine/coindcx.py`)

| Purpose | Path (POST under `api.coindcx.com`) | Body (besides `timestamp`) |
|---|---|---|
| Balances | `/exchange/v1/users/balances` | — |
| Create order | `/exchange/v1/orders/create` | `side`, `order_type`, `market`, `total_quantity`, `price_per_unit`* |
| Active orders | `/exchange/v1/orders/active_orders` | `market` (`side` optional) |
| Cancel order | `/exchange/v1/orders/cancel` | `id` |

\* `price_per_unit` only for `order_type: "limit_order"`; omit for `"market_order"`.

- `side`: `"buy"` / `"sell"` (lowercase).
- `order_type`: `"market_order"` / `"limit_order"`.
- `total_quantity`: amount of the **base** asset (e.g. BTC), not the quote value.
- **Balances** returns rows `{currency, balance, locked_balance}` (strings → cast to
  float). The client returns only non-zero rows to the `get_balance` tool.
- **Create order** returns `{"orders": [ {id, status, ...} ]}`.

## Project integration map

| Concern | File |
|---|---|
| API client (signing, market data, orders) | `app/engine/coindcx.py` |
| MCP server (the tools Claude calls) | `mcp_server.py` |
| Signal logic (`_analyze`, reuses `ema`/`rsi`) | `mcp_server.py` + `app/strategies/base.py` |
| Crypto settings (keys, dry-run, cap, quote) | `app/config/settings.py` |
| Order audit log (dry + live) | `data/crypto/orders.json` |
| Tests (signing, parsing, analyzer, order guards) | `tests/engine/test_coindcx.py`, `tests/test_mcp_server.py` |

## Debugging checklist

1. **401 / "Invalid request signature"** → the signed bytes ≠ the sent bytes. Confirm you
   sign `raw` and POST `raw` (not a re-`json.dumps`'d dict). Check the secret has no stray
   whitespace from copy-paste.
2. **401 / timestamp error** → system clock skew, or seconds instead of milliseconds.
   Must be `int(time.time() * 1000)`.
3. **Candles 404 / empty** → you passed the market symbol (`BTCINR`) instead of the pair
   code (`I-BTC_INR`); resolve via `markets_details`.
4. **403 on private calls** → an IP bind is set on the key but your IP changed; remove the
   bind (dynamic home IP) or update it.
5. **Order rejected (min size/notional)** → below the pair's `min_quantity`/`min_notional`
   from `markets_details`; raise the quantity.
6. **Behaviour differs from this skill** → https://docs.coindcx.com is the source of
   truth; update `app/engine/coindcx.py` and this skill together.
