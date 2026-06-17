"""Core market-data models shared by every layer of the bot."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class Candle:
    """One OHLCV bar for a symbol.

    Attributes:
        symbol: NSE ticker, e.g. "RELIANCE".
        ts: Bar timestamp (timezone-aware, IST).
        open: Opening price.
        high: High price.
        low: Low price.
        close: Closing price.
        volume: Traded volume (0 for LTP-built live candles).
    """

    symbol: str
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
