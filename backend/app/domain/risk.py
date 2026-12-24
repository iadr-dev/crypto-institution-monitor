"""Liquidation distance and the risk bands used for colour coding everywhere."""

from __future__ import annotations

from app.domain.models import RiskLevel, Side

# Upper bound (exclusive) of liquidation distance in percent -> risk level. Checked in order.
RISK_BANDS: tuple[tuple[float, RiskLevel], ...] = (
    (10.0, RiskLevel.CRITICAL),
    (25.0, RiskLevel.HIGH),
    (50.0, RiskLevel.MEDIUM),
)


def liquidation_distance_pct(side: Side, mark_price: float, liquidation_price: float | None) -> float | None:
    """How far price must move against the position before liquidation, as % of mark price."""
    if liquidation_price is None or liquidation_price <= 0 or mark_price <= 0 or side is Side.FLAT:
        return None
    gap = mark_price - liquidation_price if side is Side.LONG else liquidation_price - mark_price
    return max(gap / mark_price * 100.0, 0.0)


def risk_level(distance_pct: float | None) -> RiskLevel:
    if distance_pct is None:
        return RiskLevel.NONE
    for upper_bound, level in RISK_BANDS:
        if distance_pct < upper_bound:
            return level
    return RiskLevel.LOW
