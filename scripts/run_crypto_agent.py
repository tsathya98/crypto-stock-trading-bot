"""Run the autonomous 24/7 crypto loop until stopped (Ctrl-C).

Deterministic, no LLM — scans the watchlist each tick, enters BUY signals, and
manages trailing-stop / target / kill-switch exits. Honours ``crypto_dry_run``
(default True), so this is paper-safe until you flip it off in ``.env``.

Usage:  uv run python scripts/run_crypto_agent.py
Tune via .env: CRYPTO_WATCHLIST, CRYPTO_LOOP_INTERVAL, CRYPTO_MIN_CONFIDENCE,
CRYPTO_MAX_POSITIONS, CRYPTO_ATR_TRAIL_MULT, CRYPTO_MAX_DRAWDOWN_PCT, CRYPTO_DRY_RUN.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.engine.crypto_loop import run_loop

if __name__ == "__main__":
    try:
        asyncio.run(run_loop())
    except KeyboardInterrupt:
        print("\n[crypto-loop] stopped.")
