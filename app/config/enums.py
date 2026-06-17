"""Shared enums for the trading bot."""

from enum import StrEnum


class Side(StrEnum):
    """Trade direction."""

    BUY = "BUY"
    SELL = "SELL"


class OrderStatus(StrEnum):
    """Lifecycle states of an order."""

    FILLED = "FILLED"
    REJECTED = "REJECTED"


class ExitReason(StrEnum):
    """Why a position was closed."""

    STOP_LOSS = "STOP_LOSS"
    TARGET = "TARGET"
    SQUARE_OFF = "SQUARE_OFF"
    SIGNAL = "SIGNAL"
    KILL_SWITCH = "KILL_SWITCH"


class StrategyName(StrEnum):
    """Registered strategy identifiers used in instrument config."""

    ORB = "orb"
    EMA_CROSS = "ema_cross"
    VWAP_REVERSION = "vwap_reversion"
