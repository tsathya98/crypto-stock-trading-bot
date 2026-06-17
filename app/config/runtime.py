"""Runtime-tunable settings, persisted to data/settings.json.

Unlike app.config.settings (env-driven, fixed at process start), these values
are editable from the dashboard Config page while the server runs. Keep the
schema in DEFAULTS — unknown keys are ignored on update.
"""

import json

from app.config.settings import settings

RUNTIME_PATH = settings.data_dir / "settings.json"

# max_investment: hard cap (INR) on the notional of any accepted trade idea.
# Deliberately tiny by default — the user must consciously raise it.
# reco_mode: "agent" = technical + news fusion (+ optional AI filter);
#            "quant" = pure formula on daily history (momentum/200DMA/52w-high/RSI),
#            news and AI fully off. Recommendations flow in BOTH modes.
# trading_mode: "paper" = simulated positions (default); "live" = clean real-money
#               site — paper trades and reco-accepts are REJECTED server-side, the
#               Trade page goes live-only. Live orders still require the .env gates.
# agent_enabled: master switch for the autonomous intraday Agent (default OFF).
# agent_max_positions: how many intraday stocks the Agent may hold at once.
# agent_per_trade_budget: target notional (INR) per Agent position. Still capped
#               by max_investment and the .env live-trading gates — raise
#               max_investment to >= this for the Agent to deploy the full amount.
DEFAULTS = {
    "max_investment": 100.0,
    "reco_mode": "agent",
    "trading_mode": "paper",
    "agent_enabled": False,
    "agent_max_positions": 3,
    "agent_per_trade_budget": 10000.0,
}


def get_runtime() -> dict:
    """Return current runtime settings, falling back to DEFAULTS per key.

    Returns:
        Dict with every key from DEFAULTS, overridden by data/settings.json.
    """
    if RUNTIME_PATH.exists():
        return {**DEFAULTS, **json.loads(RUNTIME_PATH.read_text())}
    return dict(DEFAULTS)


def update_runtime(**kwargs) -> dict:
    """Update and persist runtime settings (known keys only).

    Args:
        **kwargs: Keys from DEFAULTS; None values are ignored.

    Returns:
        The full settings dict after the update.
    """
    data = get_runtime()
    data.update({k: v for k, v in kwargs.items() if k in DEFAULTS and v is not None})
    RUNTIME_PATH.parent.mkdir(parents=True, exist_ok=True)
    RUNTIME_PATH.write_text(json.dumps(data, indent=2))
    return data
