"""Pure market maths: funding, entry-chasing, order distance, execution style, order-kind registry."""

from __future__ import annotations

from app.domain.models import ExecutionStyle, OrderKind, Side

HOURS_PER_YEAR = 24 * 365

# Hyperliquid `orderType` -> kind. Anything not listed (plain "Limit", ...) is a LIMIT order.
ORDER_KINDS: dict[str, OrderKind] = {
    "Stop Market": OrderKind.STOP_LOSS,
    "Stop Limit": OrderKind.STOP_LOSS,
    "Take Profit Market": OrderKind.TAKE_PROFIT,
    "Take Profit Limit": OrderKind.TAKE_PROFIT,
    "Trailing Stop Market": OrderKind.TRAILING_STOP,
    "Trailing Stop Limit": OrderKind.TRAILING_STOP,
}

# Share of merged notional that crossed the spread: at or above TAKER_SHARE reads "taker", at or below MAKER_SHARE "maker".
TAKER_SHARE = 0.7
MAKER_SHARE = 0.3


def order_kind(order_type: str) -> OrderKind:
    return ORDER_KINDS.get(order_type, OrderKind.LIMIT)


def classify_execution(crossed_usd: float, usd_value: float, twap: bool) -> ExecutionStyle:
    if twap:
        return ExecutionStyle.TWAP
    if usd_value <= 0:
        return ExecutionStyle.MIXED
    share = crossed_usd / usd_value
    if share >= TAKER_SHARE:
        return ExecutionStyle.TAKER
    if share <= MAKER_SHARE:
        return ExecutionStyle.MAKER
    return ExecutionStyle.MIXED


def move_since_entry_pct(side: Side, entry_price: float, mark_price: float) -> float | None:
    """Price move since the whale's entry, signed in the position's favour (> 0: copying now is chasing)."""
    if entry_price <= 0 or side is Side.FLAT:
        return None
    move = (mark_price - entry_price) if side is Side.LONG else (entry_price - mark_price)
    return move / entry_price * 100.0


def pays_funding(side: Side, hourly_rate: float) -> bool:
    return (side is Side.LONG and hourly_rate > 0) or (side is Side.SHORT and hourly_rate < 0)


def funding_apr_pct(hourly_rate_pct: float) -> float:
    return hourly_rate_pct * HOURS_PER_YEAR


def premium_pct(mark_price: float, oracle_price: float) -> float | None:
    if oracle_price <= 0:
        return None
    return (mark_price - oracle_price) / oracle_price * 100.0


def distance_pct(reference_price: float | None, mark_price: float) -> float | None:
    if reference_price is None or mark_price <= 0:
        return None
    return abs(reference_price - mark_price) / mark_price * 100.0
