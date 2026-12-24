"""Trader track-record maths."""

from __future__ import annotations

from collections.abc import Iterable


def win_rate_pct(order_pnls: Iterable[float]) -> float | None:
    """Share of closed orders that made money; None when nothing closed."""
    pnls = list(order_pnls)
    if not pnls:
        return None
    return sum(1 for pnl in pnls if pnl > 0) / len(pnls) * 100.0
