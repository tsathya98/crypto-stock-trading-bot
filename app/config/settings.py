"""Application settings loaded from environment / .env file.

All tunable knobs (capital, risk limits, broker credentials, paths) live here
so the engine, scripts, API, and dashboard share one source of truth.
"""

from datetime import time
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Central configuration for the trading bot.

    Values can be overridden via environment variables or a `.env` file at the
    project root (e.g. `CAPITAL=200000`, `ANGEL_API_KEY=...`).
    """

    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    # Capital & risk
    capital: float = 100_000.0  # virtual capital in INR for paper/backtest
    risk_per_trade_pct: float = 1.0  # max % of capital risked per trade (hard stop)
    max_daily_loss_pct: float = 3.0  # kill switch: halt trading for the day
    max_open_positions: int = 5
    max_positions_per_sector: int = 2  # correlation filter
    slippage_pct: float = 0.03  # assumed slippage per fill side
    square_off: time = time(15, 20)  # mandatory intraday square-off (IST)
    market_open: time = time(9, 15)
    market_close: time = time(15, 30)

    # Data
    data_dir: Path = PROJECT_ROOT / "data"
    candle_interval: str = "5m"
    history_days: int = 55  # yfinance 5m limit is ~60 days
    # Live price source for the dashboard/recos: "yfinance" (real public quotes,
    # no broker login, ~15s fresh during market hours) or "investright" (broker
    # LTP, needs a daily token + whitelisted IP).
    price_source: str = "yfinance"
    yf_poll_seconds: float = 20.0  # be polite to Yahoo's free endpoint

    # HDFC Securities InvestRight Open API (free) - the broker: auth, live
    # prices, and orders. Historical backfill comes from yfinance (public data;
    # InvestRight's API exposes no historical candles).
    investright_api_key: str = ""
    investright_api_secret: str = ""
    investright_redirect_url: str = "https://example.com/callback"

    # OpenAI agent (optional) - leave empty to disable the AI signal filter
    openai_api_key: str = ""
    openai_model: str = "gpt-5.5"
    agent_enabled: bool = True
    agent_timeout_seconds: float = 5.0
    agent_max_retries: int = 2
    agent_circuit_breaker_threshold: int = 5

    # Symbol research cache / pre-warmer. The keyless headlines for the
    # universe + open positions refresh in the background during market hours
    # so the Trade page is instant. The OpenAI deep brief stays click-only
    # unless research_prewarm_deep is opted into (it is billed per call).
    research_cache_minutes: float = 30.0
    research_prewarm: bool = True
    research_prewarm_deep: bool = False

    # Telegram reports (free) - leave empty to disable
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # Live (real-money) order placement via InvestRight. OFF by default: real
    # orders are impossible unless explicitly enabled here. Even when enabled,
    # dry-run is ON by default — every guardrail and the security-id/token
    # resolution run, but the final POST is short-circuited until you turn it
    # off. Review SEBI algo-trading rules before going live with real capital.
    live_trading_enabled: bool = False
    live_trading_dry_run: bool = True

    # API server
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    # ----- Crypto (CoinDCX) — the 24/7 MCP trading agent -----------------------
    # Trade-enabled key + secret from coindcx.com → API Dashboard. Create the
    # key with WITHDRAWAL PERMISSION OFF (the trading API has no withdrawal
    # endpoint anyway, so a leaked key can trade but never move funds out).
    coindcx_api_key: str = ""
    coindcx_api_secret: str = ""
    # Safety gate: when True (default) the MCP server simulates fills and never
    # hits the live order endpoint. Flip to False only after a clean dry run.
    crypto_dry_run: bool = True
    # Hard cap on a single order's value in quote currency (INR for *INR pairs,
    # USDT for *USDT pairs). The MCP place_order tool rejects anything above it.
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
    crypto_watchlist: str = "BTCINR,ETHINR,SOLINR"  # comma-separated markets to scan
    crypto_loop_interval: float = 300.0             # seconds between ticks (5 min)
    crypto_candle_interval: str = "5m"              # candle size the signal reads
    crypto_min_confidence: float = 0.6              # only act on signals at/above this
    crypto_max_positions: int = 2                   # max concurrent open positions
    crypto_trail_pct: float = 3.0                   # trailing-stop distance below the high-water mark
    crypto_max_drawdown_pct: float = 10.0           # kill switch: halt+flatten if equity drops this % from peak


settings = Settings()
