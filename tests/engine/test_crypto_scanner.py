"""Tests for app/engine/crypto_scanner.py — the liquidity-ranked market scan."""

from unittest.mock import AsyncMock

from app.engine import crypto_scanner
from app.engine.coindcx import CoinDCXError


def _candles(closes):
    """Build OHLCV candle dicts from a close-price series."""
    return [{"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1} for c in closes]


class _FakeClient:
    """CoinDCX stand-in: 2 INR markets (+ 1 non-INR), tickers, per-pair candles."""

    def __init__(self, candle_error_pair=None):
        self.markets = AsyncMock(
            return_value=[
                {"coindcx_name": "BTCINR", "pair": "I-BTC_INR"},
                {"coindcx_name": "ETHINR", "pair": "I-ETH_INR"},
                {"coindcx_name": "DOGEUSDT", "pair": "B-DOGE_USDT"},  # non-INR → filtered out
            ]
        )
        self.ticker = AsyncMock(
            return_value=[
                {"market": "BTCINR", "last_price": "100", "volume": "1000"},  # most liquid
                {"market": "ETHINR", "last_price": "50", "volume": "100"},
            ]
        )
        series = {
            "I-BTC_INR": _candles([100.0 + i for i in range(60)]),  # rising → BUY
            "I-ETH_INR": _candles([100.0] * 60),  # flat → FLAT
        }

        async def candles(pair, **_):
            if pair == candle_error_pair:
                raise CoinDCXError("boom")
            return series[pair]

        self.candles = candles


async def test_scan_filters_quote_and_ranks_buy_first():
    """Non-INR pairs are excluded; the BUY-eligible market sorts ahead of the flat one."""
    out = await crypto_scanner.scan_markets(
        _FakeClient(), quote="INR", interval="1h", universe=10, top_n=8, min_confidence=0.5
    )
    markets = [s["market"] for s in out]
    assert "DOGEUSDT" not in markets
    assert markets[0] == "BTCINR" and out[0]["side"] == "BUY"


async def test_scan_skips_markets_whose_candles_fail():
    """A candle-fetch error drops that market from the results, not the whole scan."""
    out = await crypto_scanner.scan_markets(
        _FakeClient(candle_error_pair="I-BTC_INR"), quote="INR", universe=10, top_n=8
    )
    assert [s["market"] for s in out] == ["ETHINR"]


async def test_liquid_markets_ranks_by_turnover_and_filters_quote():
    """liquid_markets keeps only the quote currency and orders by 24h turnover."""
    out = await crypto_scanner.liquid_markets(_FakeClient(), quote="INR", n=10)
    assert out == [
        ("BTCINR", "I-BTC_INR"),
        ("ETHINR", "I-ETH_INR"),
    ]  # DOGEUSDT filtered, BTC most liquid
