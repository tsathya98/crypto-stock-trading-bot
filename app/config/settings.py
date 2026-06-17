"""Application settings loaded from environment / .env file.

All tunable knobs (CoinDCX credentials, order-safety caps, paper-book and loop
parameters, paths) live here so the MCP server, the autonomous loop, and the
scripts share one source of truth.
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Central configuration for the CoinDCX crypto agent.

    Values can be overridden via environment variables or a `.env` file at the
    project root (e.g. `COINDCX_API_KEY=...`, `CRYPTO_MAX_ORDER_VALUE=300`).
    """

    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    data_dir: Path = PROJECT_ROOT / "data"

    # ----- CoinDCX credentials -------------------------------------------------
    # Trade-enabled key + secret from coindcx.com → API Dashboard. Create the
    # key with WITHDRAWAL PERMISSION OFF (the trading API has no withdrawal
    # endpoint anyway, so a leaked key can trade but never move funds out).
    coindcx_api_key: str = ""
    coindcx_api_secret: str = ""

    # ----- Order safety --------------------------------------------------------
    # When True (default) the MCP server / loop simulate fills and never hit the
    # live order endpoint. Flip to False only after a clean dry-run session.
    crypto_dry_run: bool = True
    # Hard cap on a single order's value in quote currency (INR for *INR pairs,
    # USDT for *USDT pairs). execute_order rejects entries above it.
    crypto_max_order_value: float = 500.0
    # Default quote currency for sizing/sanity checks ("INR" or "USDT").
    crypto_quote: str = "INR"
    # Starting quote-currency cash for the paper book (defaults to the live
    # wallet balance ~₹1,100). Seeds data/crypto/positions.json on first fill.
    crypto_paper_cash: float = 1100.0
    # Per-side spot fee assumed when marking the paper book (CoinDCX taker ~0.5%).
    # Applied to both legs so realised PnL is net of fees, not gross.
    crypto_fee_pct: float = 0.5

    # ----- Autonomous 24/7 loop (app/engine/crypto_loop.py) --------------------
    # Deterministic (no LLM): each tick scans the watchlist, enters BUY signals,
    # and manages trailing-stop / target / kill-switch exits. Honours dry-run +
    # the value cap, so it is paper-safe until crypto_dry_run is flipped off.
    crypto_watchlist: str = "BTCINR,ETHINR,SOLINR"  # fallback markets when scanning is off
    crypto_loop_interval: float = 300.0             # seconds between ticks (5 min)
    crypto_candle_interval: str = "1h"              # candle size the signal reads
    crypto_min_confidence: float = 0.6              # only act on signals at/above this
    crypto_max_positions: int = 2                   # max concurrent open positions
    crypto_atr_trail_mult: float = 3.0              # trailing stop = high-water − N·ATR (lets winners run)
    crypto_max_drawdown_pct: float = 10.0           # kill switch: halt+flatten if equity drops this % from peak
    # Market scanner — instead of the fixed 3-coin watchlist, rank the whole quote
    # universe by 24h liquidity and read the most-liquid slice through the signal.
    crypto_scan_enabled: bool = True                # scan the market each tick (vs the fixed watchlist)
    crypto_scan_universe: int = 20                  # most-liquid markets read per scan (bounds API load)
    crypto_scan_top_n: int = 8                      # candidates kept/shown per scan

    # ----- Strategy mode (signal vs hold/DCA) ----------------------------------
    # Walk-forward across 20 coins proved every active signal strategy loses to
    # buy-and-hold net of fees (docs/research/edge-hunt-ledger.md), so the honest
    # default is to hold, not churn:
    #   "signal" — the deterministic EMA/RSI entry + ATR-trailing-stop loop above.
    #   "hold"   — periodically buy the top-liquidity large-caps and hold; no signal
    #              churn and no stop-loss (riding through dips is the whole point).
    crypto_strategy: str = "hold"
    # Fixed DCA basket — the safest big coins. Empty falls back to auto-scanning the
    # top crypto_dca_basket_n most-liquid non-pegged large-caps (which pulls in smaller
    # alts like ZEC); a fixed list keeps the hold concentrated on what you trust.
    crypto_hold_markets: str = "BTCINR,ETHINR"
    crypto_dca_basket_n: int = 3          # top-liquidity large-caps when crypto_hold_markets is empty
    crypto_dca_amount: float = 200.0      # quote-currency invested per DCA round (split across the basket)
    crypto_dca_every_hours: float = 24.0  # hours between DCA buys


settings = Settings()
