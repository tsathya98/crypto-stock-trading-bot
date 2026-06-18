"""CoinDCX exchange client: public market data + signed private trading.

CoinDCX signs every private request with HMAC-SHA256 over the JSON body using
the API secret; the API key and signature ride in headers. Public endpoints
(markets, ticker, candles) need no auth.

Safety property worth stating: the trading API has **no withdrawal endpoint**.
A leaked key can place/cancel orders within the account but cannot move funds
off the exchange — which is why this bot only ever needs a trade-enabled key.

Auth + signing is implemented straight from docs.coindcx.com. The DRY-RUN
guard and the per-order value cap live one layer up (the MCP server), so this
client stays a faithful, testable wrapper around the raw API.
"""

import asyncio
import hashlib
import hmac
import json
import time

import httpx

from app.config.settings import settings

BASE = "https://api.coindcx.com"
PUBLIC_BASE = "https://public.coindcx.com"
HTTP_TIMEOUT = httpx.Timeout(20.0)
MAX_RETRIES = 3
BACKOFF_BASE_SECONDS = 0.5
RETRY_STATUSES = {429, 500, 502, 503, 504}  # rate-limit + transient server errors


class CoinDCXError(RuntimeError):
    """Raised when the CoinDCX API rejects a request or is misconfigured."""


def _decimal(value: float) -> str:
    """Format a number as a plain decimal string (CoinDCX's JSON parser rejects scientific notation).

    Python serialises small floats like ``0.00002`` as ``"2e-05"``, which the order endpoint
    rejects with HTTP 400. CoinDCX precision tops out at 8 decimals, so format-and-strip is exact.

    Args:
        value: The numeric value (order quantity or price).

    Returns:
        A plain-decimal string, e.g. ``"0.00002"`` or ``"6425518"``.
    """
    return f"{value:.8f}".rstrip("0").rstrip(".")


class CoinDCXClient:
    """Async client for CoinDCX public market data and signed trading calls."""

    def __init__(self, api_key: str | None = None, api_secret: str | None = None) -> None:
        """Create the client.

        Args:
            api_key: CoinDCX API key. When ``None`` (the default), falls back to
                ``settings.coindcx_api_key``; pass ``""`` to force "no key" (the
                private-call guard then raises rather than silently using settings).
            api_secret: CoinDCX API secret. Same fallback as ``api_key``. Only
                needed for private (balance/order) calls; public data works without it.
        """
        self.api_key = settings.coindcx_api_key if api_key is None else api_key
        self.api_secret = settings.coindcx_api_secret if api_secret is None else api_secret
        self._client = httpx.AsyncClient(timeout=HTTP_TIMEOUT)

    @staticmethod
    def _parse(resp: httpx.Response, path: str) -> dict | list:
        """Decode a response, raising CoinDCXError on non-JSON or HTTP >= 400.

        Args:
            resp: The httpx response.
            path: Endpoint path, for error messages.

        Returns:
            The decoded JSON payload (dict or list).

        Raises:
            CoinDCXError: On an undecodable body or an error status code. The
                exchange's own ``message`` field is surfaced when present.
        """
        try:
            payload = resp.json()
        except ValueError as exc:
            raise CoinDCXError(f"{path} returned non-JSON (HTTP {resp.status_code})") from exc
        if resp.status_code >= 400:
            detail = payload.get("message", payload) if isinstance(payload, dict) else payload
            raise CoinDCXError(f"{path} failed (HTTP {resp.status_code}): {detail}")
        return payload

    async def _send(self, build) -> dict | list:
        """Run a request with bounded exponential-backoff retries.

        Retries transient transport errors and 429/5xx statuses; the thunk is
        re-invoked each attempt so a signed call re-stamps its timestamp and
        re-signs (CoinDCX rejects stale timestamps, so a retry must be fresh).

        Args:
            build: Zero-arg async thunk returning ``(response, path)``.

        Returns:
            The decoded JSON payload.

        Raises:
            CoinDCXError: After exhausting retries, or on a non-retryable error.
        """
        last: Exception | None = None
        for attempt in range(MAX_RETRIES):
            try:
                resp, path = await build()
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last = exc
            else:
                if not (resp.status_code in RETRY_STATUSES and attempt < MAX_RETRIES - 1):
                    return self._parse(resp, path)
                last = CoinDCXError(f"{path} transient HTTP {resp.status_code}")
            if attempt < MAX_RETRIES - 1:
                await asyncio.sleep(BACKOFF_BASE_SECONDS * 2 ** attempt)
        raise CoinDCXError(f"request failed after {MAX_RETRIES} attempts: {last}")

    async def _public(self, base: str, path: str, params: dict | None = None) -> dict | list:
        """GET an unauthenticated endpoint (with retries).

        Args:
            base: Host base (``BASE`` for exchange, ``PUBLIC_BASE`` for candles).
            path: Endpoint path.
            params: Optional query parameters.

        Returns:
            The decoded JSON payload.
        """
        async def build():
            return await self._client.get(f"{base}{path}", params=params), path
        return await self._send(build)

    async def _private(self, path: str, body: dict | None = None) -> dict | list:
        """POST a signed endpoint (re-stamped + re-signed per attempt, with retries).

        Args:
            path: Endpoint path under ``BASE``.
            body: Request body (a millisecond ``timestamp`` is added automatically).

        Returns:
            The decoded JSON payload.

        Raises:
            CoinDCXError: If credentials are missing or the API rejects the call.
        """
        if not self.api_key or not self.api_secret:
            raise CoinDCXError("CoinDCX API key/secret not configured — set them in .env")

        async def build():
            payload = {**(body or {}), "timestamp": int(time.time() * 1000)}
            raw = json.dumps(payload, separators=(",", ":"))
            signature = hmac.new(self.api_secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
            headers = {
                "Content-Type": "application/json",
                "X-AUTH-APIKEY": self.api_key,
                "X-AUTH-SIGNATURE": signature,
            }
            return await self._client.post(f"{BASE}{path}", content=raw, headers=headers), path
        return await self._send(build)

    # ----- Public market data ----------------------------------------------------

    async def markets(self) -> list[dict]:
        """Full market/instrument details (pair codes, precision, min sizes).

        Returns:
            List of market detail dicts (one per tradable pair).
        """
        return await self._public(BASE, "/exchange/v1/markets_details")

    async def ticker(self, market: str | None = None) -> dict | list[dict]:
        """Latest ticker(s): last price, bid/ask, 24h change and volume.

        Args:
            market: A market symbol like ``"BTCINR"`` to return one row; omit
                for the full list.

        Returns:
            The matching ticker dict, or the full list when ``market`` is None.

        Raises:
            CoinDCXError: If the requested market is not found.
        """
        data = await self._public(BASE, "/exchange/ticker")
        if market is None:
            return data
        for row in data:
            if row.get("market") == market:
                return row
        raise CoinDCXError(f"ticker: market {market!r} not found")

    async def candles(self, pair: str, interval: str = "5m", limit: int = 200,
                      *, start_ms: int | None = None, end_ms: int | None = None) -> list[dict]:
        """OHLCV candles for a pair, oldest first.

        Args:
            pair: Public-data pair code, e.g. ``"B-BTC_USDT"`` or ``"I-BTC_INR"``
                (from a market's ``pair`` field — not the same as ``market``).
            interval: Candle interval (1m, 5m, 15m, 1h, 4h, 1d, ...).
            limit: Number of candles to fetch (CoinDCX caps the response at 1000).
            start_ms: Optional inclusive window start (epoch ms).
            end_ms: Optional inclusive window end (epoch ms) — page backward by
                walking this earlier (see ``candle_history``).

        Returns:
            List of ``{open, high, low, close, volume, time}`` dicts, oldest
            first (CoinDCX returns newest first; this reverses it to match the
            oldest-first convention the indicator helpers expect).
        """
        params = {"pair": pair, "interval": interval, "limit": limit}
        if start_ms is not None:
            params["startTime"] = start_ms
        if end_ms is not None:
            params["endTime"] = end_ms
        data = await self._public(PUBLIC_BASE, "/market_data/candles", params)
        return list(reversed(data))

    async def candle_history(self, pair: str, interval: str, bars: int) -> list[dict]:
        """Assemble a long candle history, paging backward past the 1000/call API cap.

        CoinDCX returns at most 1000 candles per request, so a multi-year 4h history
        needs several calls walking ``end_ms`` earlier each time. De-duplicates by
        timestamp and returns the most-recent ``bars`` candles oldest-first, ready for
        the indicator helpers and the backtester.

        Args:
            pair: Public-data pair code (e.g. ``"I-BTC_INR"``).
            interval: Candle interval (1m/5m/15m/1h/4h/1d).
            bars: Target number of most-recent candles to assemble.

        Returns:
            List of OHLCV dicts oldest-first, length ``min(bars, available)``.
        """
        batch = await self.candles(pair, interval=interval, limit=1000)  # newest 1000
        by_time = {c["time"]: c for c in batch}
        times = sorted(by_time)
        if len(times) < 2:
            return [by_time[t] for t in times]
        step = times[1] - times[0]            # candle spacing inferred from the newest batch
        oldest = times[0]
        while len(by_time) < bars:
            end = oldest - 1                  # the API ignores endTime alone — page explicit [start, end] windows
            batch = await self.candles(pair, interval=interval, limit=1000,
                                       start_ms=end - 1000 * step, end_ms=end)
            if not batch:
                break
            new_oldest = min(c["time"] for c in batch)
            by_time.update({c["time"]: c for c in batch})
            if new_oldest >= oldest:
                break                         # no older data returned — history exhausted
            oldest = new_oldest
        return [by_time[t] for t in sorted(by_time)][-bars:]

    async def funding_rates(self) -> dict[str, float]:
        """Current perpetual-futures funding rate per futures market (real-time snapshot).

        CoinDCX exposes only this *live* snapshot — there is no historical funding
        series — so a funding-as-signal study must collect it forward over time
        (see ``scripts/log_funding.py``). The ``mkt`` field (e.g. ``"BTCUSDT"``) is
        the natural key; the ``fr`` field is the funding rate.

        Returns:
            ``{futures_market: funding_rate}`` for every instrument in the snapshot.
        """
        data = await self._public(PUBLIC_BASE, "/market_data/v3/current_prices/futures/rt")
        prices = data.get("prices", {}) if isinstance(data, dict) else {}
        return {v.get("mkt", k): v["fr"] for k, v in prices.items() if "fr" in v}

    # ----- Private (signed) ------------------------------------------------------

    async def balances(self) -> list[dict]:
        """Account balances per currency (free + locked).

        Returns:
            List of ``{currency, balance, locked_balance}`` dicts.
        """
        return await self._private("/exchange/v1/users/balances")

    async def place_order(
        self,
        market: str,
        side: str,
        total_quantity: float,
        order_type: str = "market_order",
        price_per_unit: float = 0.0,
    ) -> dict:
        """Place a spot order.

        Args:
            market: Market symbol, e.g. ``"BTCINR"``.
            side: ``"buy"`` or ``"sell"``.
            total_quantity: Quantity in the base asset (e.g. BTC amount).
            order_type: ``"market_order"`` or ``"limit_order"``.
            price_per_unit: Limit price (required for ``limit_order``).

        Returns:
            The created-order payload from CoinDCX.
        """
        body = {
            "market": market,
            "side": side,
            "order_type": order_type,
            "total_quantity": _decimal(total_quantity),  # plain decimal — CoinDCX rejects scientific notation (2e-05)
        }
        if order_type == "limit_order":
            body["price_per_unit"] = _decimal(price_per_unit)
        return await self._private("/exchange/v1/orders/create", body)

    async def active_orders(self, market: str) -> dict:
        """Open (un-filled) orders for a market.

        Args:
            market: Market symbol, e.g. ``"BTCINR"``.

        Returns:
            Payload with the list of active orders.
        """
        return await self._private("/exchange/v1/orders/active_orders", {"market": market})

    async def cancel_order(self, order_id: str) -> dict:
        """Cancel a single open order by id.

        Args:
            order_id: The order id returned by ``place_order``.

        Returns:
            The cancel-confirmation payload.
        """
        return await self._private("/exchange/v1/orders/cancel", {"id": order_id})

    async def close(self) -> None:
        """Release the underlying HTTP client."""
        await self._client.aclose()
