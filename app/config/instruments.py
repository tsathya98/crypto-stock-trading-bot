"""Instrument universe with per-symbol strategy assignment.

Each symbol maps to its sector (used by the correlation filter in risk.py)
and the strategy regime that suits its behaviour. One bot, multiple regimes:
mean-reversion for range-bound large caps, momentum/breakout for trending names.

Symbols are NSE tickers; yfinance needs the `.NS` suffix (handled in fetcher).
"""

from app.config.enums import StrategyName

INSTRUMENTS: dict[str, dict] = {
    # Banks - liquid, often range-bound intraday -> VWAP mean reversion
    "HDFCBANK": {"sector": "BANK", "strategy": StrategyName.VWAP_REVERSION},
    "ICICIBANK": {"sector": "BANK", "strategy": StrategyName.VWAP_REVERSION},
    "SBIN": {"sector": "BANK", "strategy": StrategyName.ORB},
    # IT - trends on global cues -> EMA crossover momentum
    "INFY": {"sector": "IT", "strategy": StrategyName.EMA_CROSS},
    "TCS": {"sector": "IT", "strategy": StrategyName.EMA_CROSS},
    # Energy / conglomerate - strong opening moves -> opening range breakout
    "RELIANCE": {"sector": "ENERGY", "strategy": StrategyName.ORB},
    "ONGC": {"sector": "ENERGY", "strategy": StrategyName.EMA_CROSS},
    # Auto / metals - momentum-friendly
    "TATASTEEL": {"sector": "METAL", "strategy": StrategyName.ORB},
    "M&M": {"sector": "AUTO", "strategy": StrategyName.EMA_CROSS},
    # Pharma - mean reversion
    "SUNPHARMA": {"sector": "PHARMA", "strategy": StrategyName.VWAP_REVERSION},
}


def sector_of(symbol: str) -> str:
    """Return the sector bucket for a symbol (used by the correlation filter).

    Args:
        symbol: NSE ticker, e.g. "RELIANCE".

    Returns:
        Sector name string; "OTHER" if the symbol is not in the universe.
    """
    return INSTRUMENTS.get(symbol, {}).get("sector", "OTHER")
