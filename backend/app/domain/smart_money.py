"""Smart money: who counts as a consistently profitable directional trader, and how that group is positioned.

Pure functions over leaderboard rows and positions (rules: docs/smart-money-plan.md).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from app.domain.models import PositioningStance, Side

MIN_ACCOUNT_VALUE_USD = 1_000_000.0
MIN_MONTH_VOLUME_USD = 1_000_000.0
MAX_VOLUME_PER_PNL = 200.0  # more turnover than this per dollar earned is market making
MIN_PRIOR_PNL_RATIO = 0.5  # profit before this month, relative to this month's: filters one lucky month
MIN_HOLDERS = 3  # a coin needs this many cohort wallets to be listed
LONG_SHARE_PCT = 65.0
SHORT_SHARE_PCT = 35.0


@dataclass(frozen=True, slots=True)
class LeaderboardRow:
    address: str  # lowercase
    display_name: str | None
    account_value: float
    month_pnl: float
    month_roi: float  # fraction: 0.124 = 12.4%
    month_volume: float
    all_time_pnl: float


@dataclass(frozen=True, slots=True)
class Trader:
    """A cohort member as the leaderboard describes them."""

    address: str
    display_name: str | None
    rank_roi_30d: int  # position in the cohort, 1 = best
    roi_30d_pct: float
    pnl_30d_usd: float
    pnl_all_time_usd: float
    account_value_usd: float


@dataclass(frozen=True, slots=True)
class LeaderboardRank:
    """Where one wallet stands among every leaderboard row, by 30-day PnL."""

    rank_pnl_30d: int
    of: int
    percentile: float
    pnl_30d_usd: float
    roi_30d_pct: float


@dataclass(frozen=True, slots=True)
class LeaderboardSelection:
    """Everything kept from one leaderboard download; the raw rows are dropped."""

    updated_at_ms: int
    candidates: int
    cohort: tuple[Trader, ...]
    ranks: Mapping[str, LeaderboardRank]  # the tracked wallets that are on the leaderboard, by lowercase address


@dataclass(frozen=True, slots=True)
class CohortPosition:
    coin: str
    side: Side
    notional_usd: float
    liq_distance_pct: float | None


@dataclass(frozen=True, slots=True)
class CoinPositioning:
    coin: str
    long_count: int
    short_count: int
    long_usd: float
    short_usd: float
    net_usd: float
    long_share_pct: float
    stance: PositioningStance


def is_candidate(row: LeaderboardRow) -> bool:
    """Large, profitable this month and before it, and trading directionally rather than making markets."""
    return (
        row.account_value >= MIN_ACCOUNT_VALUE_USD
        and row.month_pnl > 0
        and row.month_volume >= MIN_MONTH_VOLUME_USD
        and row.month_volume <= MAX_VOLUME_PER_PNL * row.month_pnl
        and row.all_time_pnl - row.month_pnl >= MIN_PRIOR_PNL_RATIO * row.month_pnl
    )


def select_cohort(rows: Iterable[LeaderboardRow], excluded: frozenset[str], size: int) -> tuple[int, tuple[Trader, ...]]:
    """(how many rows qualified, the best `size` of them by 30-day ROI). `excluded`: vaults and tracked wallets."""
    candidates = [row for row in rows if row.address not in excluded and is_candidate(row)]
    candidates.sort(key=lambda row: (-row.month_roi, row.address))
    cohort = tuple(
        Trader(
            address=row.address,
            display_name=row.display_name,
            rank_roi_30d=rank,
            roi_30d_pct=row.month_roi * 100.0,
            pnl_30d_usd=row.month_pnl,
            pnl_all_time_usd=row.all_time_pnl,
            account_value_usd=row.account_value,
        )
        for rank, row in enumerate(candidates[:size], start=1)
    )
    return len(candidates), cohort


def percentile(rank: int, of: int) -> float:
    return 100.0 * (1 - (rank - 1) / of)


def rank_by_month_pnl(rows: Sequence[LeaderboardRow], addresses: Iterable[str]) -> dict[str, LeaderboardRank]:
    wanted = {address.lower() for address in addresses}
    ordered = sorted(rows, key=lambda row: (-row.month_pnl, row.address))
    return {
        row.address: LeaderboardRank(
            rank_pnl_30d=rank,
            of=len(ordered),
            percentile=percentile(rank, len(ordered)),
            pnl_30d_usd=row.month_pnl,
            roi_30d_pct=row.month_roi * 100.0,
        )
        for rank, row in enumerate(ordered, start=1)
        if row.address in wanted
    }


def build_selection(
    rows: Sequence[LeaderboardRow],
    vaults: frozenset[str],
    tracked: Iterable[str],
    cohort_size: int,
    updated_at_ms: int,
) -> LeaderboardSelection:
    tracked = frozenset(address.lower() for address in tracked)
    candidates, cohort = select_cohort(rows, vaults | tracked, cohort_size)
    return LeaderboardSelection(updated_at_ms, candidates, cohort, rank_by_month_pnl(rows, tracked))


def positioning_stance(long_share_pct: float) -> PositioningStance:
    if long_share_pct >= LONG_SHARE_PCT:
        return PositioningStance.LONG
    if long_share_pct <= SHORT_SHARE_PCT:
        return PositioningStance.SHORT
    return PositioningStance.MIXED


def coin_positioning(positions: Iterable[CohortPosition]) -> list[CoinPositioning]:
    """Per coin held by at least MIN_HOLDERS wallets, largest total notional first.

    Expects at most one position per wallet and coin, which is what the exchange reports.
    """
    by_coin: dict[str, list[CohortPosition]] = {}
    for position in positions:
        by_coin.setdefault(position.coin, []).append(position)
    rows = [_positioning(coin, held) for coin, held in by_coin.items() if len(held) >= MIN_HOLDERS]
    rows.sort(key=lambda row: (-(row.long_usd + row.short_usd), row.coin))
    return rows


def _positioning(coin: str, held: Sequence[CohortPosition]) -> CoinPositioning:
    longs = [p.notional_usd for p in held if p.side is Side.LONG]
    shorts = [p.notional_usd for p in held if p.side is Side.SHORT]
    long_usd, short_usd = sum(longs), sum(shorts)
    total = long_usd + short_usd
    share = long_usd / total * 100.0 if total > 0 else 50.0
    return CoinPositioning(
        coin=coin,
        long_count=len(longs),
        short_count=len(shorts),
        long_usd=long_usd,
        short_usd=short_usd,
        net_usd=long_usd - short_usd,
        long_share_pct=share,
        stance=positioning_stance(share),
    )
