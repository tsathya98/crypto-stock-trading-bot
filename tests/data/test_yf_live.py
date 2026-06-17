"""Tests for app/data/yf_live.py (yfinance fully mocked)."""

import app.data.yf_live as yf_live


class _FakeFastInfo:
    def __init__(self, last, prev):
        self._d = {"last_price": last, "previous_close": prev}

    def __getitem__(self, key):
        return self._d[key]


def _fake_ticker(quotes: dict):
    class _Ticker:
        def __init__(self, ticker):
            self.ticker = ticker

        @property
        def fast_info(self):
            symbol = self.ticker.removesuffix(".NS")
            if symbol not in quotes:
                raise KeyError(symbol)  # yfinance raises for unknown tickers
            last, prev = quotes[symbol]
            return _FakeFastInfo(last, prev)

    return _Ticker


async def test_quote_one_maps_fast_info(monkeypatch):
    """A known ticker maps to {ltp, prev_close}."""
    monkeypatch.setattr(yf_live.yf, "Ticker", _fake_ticker({"RELIANCE": (1500.0, 1490.0)}))
    assert await yf_live.quote_one("RELIANCE") == {"ltp": 1500.0, "prev_close": 1490.0}


async def test_quote_one_returns_none_on_error(monkeypatch):
    """Unknown/delisted tickers (yfinance raises) yield None, never raise."""
    monkeypatch.setattr(yf_live.yf, "Ticker", _fake_ticker({}))
    assert await yf_live.quote_one("BOGUS") is None


async def test_poll_skips_failures(monkeypatch):
    """A batch poll keeps good quotes and silently drops failures."""
    monkeypatch.setattr(yf_live.yf, "Ticker", _fake_ticker({"INFY": (1400.0, 1410.0)}))
    out = await yf_live.poll_yf_quotes(["INFY", "BOGUS"])
    assert list(out) == ["INFY"] and out["INFY"]["ltp"] == 1400.0
