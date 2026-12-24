"""24-hour history of a position's distance to liquidation, for the dashboard sparkline.

This is an approximation. Every past point is measured against the position's CURRENT liquidation price
(the exchange does not publish the old one, and it moves when the whale changes size or margin), and candle
closes are trade prices, not mark prices. Only the final, live point is the exact figure shown beside it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.actions import DAY_MS
from app.domain.models import Candle, DistanceTrend, Side
from app.domain.risk import liquidation_distance_pct

CANDLE_INTERVAL = "30m"
CANDLE_INTERVAL_MS = 30 * 60 * 1000
# A change of no more than this many percentage points between the first and last point reads as "flat".
TREND_THRESHOLD_PCT = 0.5


@dataclass(frozen=True, slots=True)
class DistancePoint:
    t: int
    pct: float | None


@dataclass(frozen=True, slots=True)
class DistanceHistory:
    interval_ms: int
    points: list[DistancePoint]  # oldest first
    trend: DistanceTrend


def distance_trend(first_pct: float, last_pct: float) -> DistanceTrend:
    """A rising distance to liquidation means safer."""
    change = last_pct - first_pct
    if change > TREND_THRESHOLD_PCT:
        return DistanceTrend.SAFER
    if change < -TREND_THRESHOLD_PCT:
        return DistanceTrend.RISKIER
    return DistanceTrend.FLAT


def distance_history(
    side: Side,
    liquidation_price: float | None,
    candles: Sequence[Candle],
    now_ms: int,
    live_pct: float | None,
) -> DistanceHistory | None:
    """Closed candles of the last 24h, then `live_pct` at `now_ms`. None without a liquidation price or candles."""
    if live_pct is None:
        return None
    points = [
        DistancePoint(c.close_ms, liquidation_distance_pct(side, c.close, liquidation_price))
        for c in candles
        if now_ms - DAY_MS <= c.close_ms < now_ms  # the forming candle is replaced by the live point
    ]
    first_pct = next((p.pct for p in points if p.pct is not None), None)
    if first_pct is None:
        return None
    points.append(DistancePoint(now_ms, live_pct))
    return DistanceHistory(CANDLE_INTERVAL_MS, points, distance_trend(first_pct, live_pct))
