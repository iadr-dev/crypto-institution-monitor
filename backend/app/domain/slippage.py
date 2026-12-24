"""Slippage of copying a position, by walking the visible order book."""

from __future__ import annotations

from collections.abc import Sequence

from app.domain.models import BookLevel, OrderBook, Side

TIERS_USD: tuple[int, ...] = (10_000, 100_000, 1_000_000)


def walk_book(levels: Sequence[BookLevel], notional_usd: float, mid: float, buying: bool) -> float | None:
    """Cost in bps versus mid of filling `notional_usd` through `levels` (best price first).

    Positive means you pay more than mid (buying above it, selling below it). Returns None when the
    visible levels cannot fill the whole notional.
    """
    if mid <= 0 or notional_usd <= 0:
        return None
    remaining, coins = notional_usd, 0.0
    for level in levels:
        take = min(remaining, level.price * level.size)
        coins += take / level.price
        remaining -= take
        if remaining <= 1e-9:
            vwap = notional_usd / coins
            return ((vwap - mid) if buying else (mid - vwap)) / mid * 10_000.0
    return None


def book_mid(book: OrderBook) -> float | None:
    if not book.bids or not book.asks:
        return None
    return (book.bids[0].price + book.asks[0].price) / 2.0


def copy_slippage(book: OrderBook, position_side: Side) -> tuple[bool, list[tuple[int, float | None]]] | None:
    """`(buying, [(tier_usd, bps | None), ...])` for copying a position of `position_side`; None without a usable book."""
    mid = book_mid(book)
    if mid is None or position_side is Side.FLAT:
        return None
    buying = position_side is Side.LONG
    levels = book.asks if buying else book.bids
    return buying, [(tier, walk_book(levels, tier, mid, buying)) for tier in TIERS_USD]
