"""Tests for app/engine/coindcx.py — signing, parsing, public/private calls."""

import hashlib
import hmac
import json
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.engine.coindcx import CoinDCXClient, CoinDCXError


def _resp(payload, status=200):
    """Build a fake httpx response with .json()/.status_code."""
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = payload
    return resp


def _client(monkeypatch, *, key="k", secret="s"):
    """A CoinDCXClient whose underlying httpx client is fully mocked."""
    client = CoinDCXClient(api_key=key, api_secret=secret)
    client._client = MagicMock()
    client._client.get = AsyncMock()
    client._client.post = AsyncMock()
    return client


def test_parse_returns_payload():
    """A 2xx JSON body is returned as-is."""
    assert CoinDCXClient._parse(_resp({"ok": 1}), "/x") == {"ok": 1}


@pytest.mark.parametrize(
    "resp",
    [
        _resp({"error": "bad"}, status=422),  # error status
        MagicMock(status_code=200, json=MagicMock(side_effect=ValueError)),  # non-JSON
    ],
)
def test_parse_raises_on_error(resp):
    """Non-2xx and undecodable bodies both raise CoinDCXError."""
    with pytest.raises(CoinDCXError):
        CoinDCXClient._parse(resp, "/x")


async def test_ticker_finds_market(monkeypatch):
    """ticker(market) returns the matching row from the full list."""
    client = _client(monkeypatch)
    client._client.get.return_value = _resp([{"market": "BTCINR", "last_price": "1"}])
    assert (await client.ticker("BTCINR"))["last_price"] == "1"


async def test_ticker_missing_market_raises(monkeypatch):
    """An unknown market raises rather than returning None."""
    client = _client(monkeypatch)
    client._client.get.return_value = _resp([{"market": "ETHINR"}])
    with pytest.raises(CoinDCXError):
        await client.ticker("BTCINR")


async def test_candles_reversed_to_oldest_first(monkeypatch):
    """CoinDCX returns newest-first; the client flips to oldest-first."""
    client = _client(monkeypatch)
    client._client.get.return_value = _resp([{"time": 3}, {"time": 2}, {"time": 1}])
    assert [c["time"] for c in await client.candles("B-BTC_USDT")] == [1, 2, 3]


async def test_candle_history_pages_backward(monkeypatch):
    """candle_history pages older windows, de-dupes by time, and returns the newest ``bars`` oldest-first."""
    client = _client(monkeypatch)
    # newest batch, then an older batch, then a no-progress batch (history exhausted → stop).
    client.candles = AsyncMock(
        side_effect=[
            [{"time": 300}, {"time": 400}],  # first (newest 1000) call
            [{"time": 100}, {"time": 200}],  # paged-back window
            [{"time": 100}],  # no older data → loop breaks
        ]
    )
    out = await client.candle_history("I-BTC_INR", "4h", bars=3)
    assert [c["time"] for c in out] == [200, 300, 400]  # oldest-first, trimmed to the newest 3


async def test_funding_rates_keys_by_market(monkeypatch):
    """funding_rates flattens the snapshot to {futures_market: funding_rate}, skipping rows without fr."""
    client = _client(monkeypatch)
    client._client.get.return_value = _resp(
        {
            "prices": {
                "B-BTC_USDT": {"mkt": "BTCUSDT", "fr": 0.0001},
                "B-ETH_USDT": {"mkt": "ETHUSDT"},  # no funding rate → skipped
            }
        }
    )
    assert await client.funding_rates() == {"BTCUSDT": 0.0001}


async def test_private_requires_credentials():
    """A private call without key/secret raises before any request."""
    client = CoinDCXClient(api_key="", api_secret="")
    with pytest.raises(CoinDCXError):
        await client.balances()


async def test_private_signs_body(monkeypatch):
    """The signature header is HMAC-SHA256 of the exact JSON body sent."""
    monkeypatch.setattr("app.engine.coindcx.time.time", lambda: 1.0)
    client = _client(monkeypatch, secret="topsecret")
    client._client.post.return_value = _resp([{"currency": "INR", "balance": "0"}])
    await client.balances()
    _, kwargs = client._client.post.call_args
    sent_body = kwargs["content"]
    expected = hmac.new(b"topsecret", sent_body.encode(), hashlib.sha256).hexdigest()
    assert kwargs["headers"]["X-AUTH-SIGNATURE"] == expected
    assert kwargs["headers"]["X-AUTH-APIKEY"] == "k"
    assert json.loads(sent_body)["timestamp"] == 1000  # seconds -> ms


async def test_send_retries_transient_status(monkeypatch):
    """A 503 is retried and the following success is returned."""
    monkeypatch.setattr("app.engine.coindcx.asyncio.sleep", AsyncMock())
    client = _client(monkeypatch)
    client._client.get = AsyncMock(
        side_effect=[_resp({"e": 1}, status=503), _resp([{"market": "BTCINR"}])]
    )
    assert await client.ticker("BTCINR") == {"market": "BTCINR"}
    assert client._client.get.await_count == 2


async def test_send_raises_after_exhausting_retries(monkeypatch):
    """Persistent transport errors raise CoinDCXError after the retry budget."""
    monkeypatch.setattr("app.engine.coindcx.asyncio.sleep", AsyncMock())
    client = _client(monkeypatch)
    client._client.get = AsyncMock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(CoinDCXError):
        await client.ticker("BTCINR")
    assert client._client.get.await_count == 3


async def test_place_limit_order_includes_price(monkeypatch):
    """A limit order carries price_per_unit; quantity/price are plain-decimal strings (no sci notation)."""
    client = _client(monkeypatch)
    client._client.post.return_value = _resp({"orders": []})
    await client.place_order("BTCINR", "buy", 0.00002, "limit_order", 100.0)
    body = json.loads(client._client.post.call_args.kwargs["content"])
    assert body["price_per_unit"] == "100" and body["order_type"] == "limit_order"
    assert body["total_quantity"] == "0.00002"  # not "2e-05" — CoinDCX rejects scientific notation
