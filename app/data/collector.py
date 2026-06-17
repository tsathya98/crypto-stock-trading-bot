"""Live candle collection: InvestRight LTP ticks -> OHLC bars -> Parquet store.

The broker has no historical endpoint, so during market hours we poll LTP and
build native candles ourselves. LTP carries no volume, so collected candles
have ``volume=0`` — VWAP-based logic stays inert on them (yfinance backfill
has real volume).
"""

import asyncio
import logging
from datetime import datetime, timedelta

import pandas as pd

from app.config.settings import settings
from app.data.live import IST
from app.data.store import save_candles
from app.engine.investright import InvestRightClient, InvestRightError, load_access_token

logger = logging.getLogger(__name__)


def _interval_minutes(interval: str) -> int:
    """Parse an interval string like "5m" into minutes.

    Args:
        interval: Interval string ("1m", "5m", "15m", ...).

    Returns:
        Whole minutes per bar.
    """
    return int(interval.rstrip("m") or 5)


class CandleBuilder:
    """Accumulates LTP ticks into fixed-interval OHLC candles for one symbol."""

    def __init__(self, symbol: str, interval: str) -> None:
        """Create a builder.

        Args:
            symbol: NSE ticker.
            interval: Candle interval, e.g. "5m".
        """
        self.symbol = symbol
        self.minutes = _interval_minutes(interval)
        self._bucket: datetime | None = None
        self._ohlc: list[float] | None = None  # [open, high, low, close]
        self._completed: list[dict] = []

    def _bucket_of(self, ts: datetime) -> datetime:
        """Floor a timestamp to its candle bucket start.

        Args:
            ts: Tick timestamp (IST).

        Returns:
            Bucket-start timestamp.
        """
        floored_minute = ts.minute - ts.minute % self.minutes
        return ts.replace(minute=floored_minute, second=0, microsecond=0)

    def update(self, price: float, ts: datetime) -> None:
        """Fold one tick into the current candle, rolling buckets as needed.

        Args:
            price: Last traded price.
            ts: Tick timestamp (IST).
        """
        bucket = self._bucket_of(ts)
        if self._bucket is not None and bucket > self._bucket:
            self._finish()
        if self._ohlc is None:
            self._bucket, self._ohlc = bucket, [price, price, price, price]
            return
        self._ohlc[1] = max(self._ohlc[1], price)
        self._ohlc[2] = min(self._ohlc[2], price)
        self._ohlc[3] = price

    def _finish(self) -> None:
        """Move the in-progress candle to the completed list."""
        if self._bucket is None or self._ohlc is None:
            return
        o, h, l, c = self._ohlc
        self._completed.append(
            {"ts": self._bucket, "open": o, "high": h, "low": l, "close": c, "volume": 0.0}
        )
        self._bucket, self._ohlc = None, None

    def pop_completed(self) -> pd.DataFrame | None:
        """Drain finished candles as a store-ready frame.

        Returns:
            OHLCV frame indexed by bucket timestamp, or None when nothing
            has completed since the last call.
        """
        if not self._completed:
            return None
        rows, self._completed = self._completed, []
        df = pd.DataFrame(rows).set_index("ts")
        return df

    def flush(self) -> pd.DataFrame | None:
        """Close the in-progress candle (end of session) and drain everything.

        Returns:
            Same as pop_completed().
        """
        self._finish()
        return self.pop_completed()


async def collect_live(symbol_tokens: dict[str, str], interval: str, poll: float) -> None:
    """Poll LTP until market close, persisting each finished candle.

    Args:
        symbol_tokens: Symbol -> InvestRight security id (from
            resolve_security_ids()).
        interval: Candle interval to build, e.g. "5m".
        poll: Seconds between LTP polls.
    """
    client = InvestRightClient(load_access_token())
    builders = {symbol: CandleBuilder(symbol, interval) for symbol in symbol_tokens}
    by_token = {str(token): symbol for symbol, token in symbol_tokens.items()}
    instruments = [{"exchange": "NSE", "token": str(t)} for t in symbol_tokens.values()]
    try:
        while datetime.now(IST).time() < settings.market_close:
            try:
                rows = await client.fetch_ltp(instruments)
                now = datetime.now(IST)
                for row in rows:
                    symbol = by_token.get(str(row.get("token")))
                    if symbol and row.get("ltp") is not None:
                        builders[symbol].update(float(row["ltp"]), now)
                for symbol, builder in builders.items():
                    done = builder.pop_completed()
                    if done is not None:
                        total = save_candles(symbol, interval, done)
                        logger.info("%s: +%d candle(s), %d stored", symbol, len(done), total)
            except InvestRightError as exc:
                logger.warning("LTP poll failed (will retry): %s", exc)
            await asyncio.sleep(poll)
        for symbol, builder in builders.items():
            done = builder.flush()
            if done is not None:
                save_candles(symbol, interval, done)
        logger.info("Market closed — collection finished")
    finally:
        await client.close()
