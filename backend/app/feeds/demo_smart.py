"""Demo data for the smart-money view: a made-up leaderboard run through the real selection rules."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from dataclasses import replace

from app.domain.models import AccountSnapshot, Position, Wallet
from app.domain.smart_money import LeaderboardRank, LeaderboardRow, LeaderboardSelection, build_selection, percentile

COHORT_SIZE = 30
CANDIDATES = 254
LEADERBOARD_ROWS = 48_724
NAMES = {1: "BobbyBigSize", 4: "quiet-compounder", 9: "海鲸一号", 17: "LongNameForLayoutXYZ"}
# Coins only the cohort holds, so the list is long enough for the "more" toggle.
EXTRA_PRICES = {"DOGE": 0.31, "XRP": 2.2, "SUI": 3.9}
# coin -> (share of traders holding it, share of those who are long, typical notional USD)
CROWD = {
    "BTC": (0.6, 0.85, 6_000_000.0),
    "ETH": (0.5, 0.2, 3_500_000.0),
    "HYPE": (0.45, 0.55, 2_000_000.0),
    "SOL": (0.35, 0.8, 1_200_000.0),
    "DOGE": (0.25, 0.3, 500_000.0),
    "XRP": (0.2, 0.5, 450_000.0),
    "SUI": (0.15, 0.75, 300_000.0),
}
# wallet label -> (rank by 30d PnL, 30d ROI %); a missing label is not on the leaderboard
RANKS = {
    "BTC Short": (12, 18.4),
    "BTC Flip": (140, 9.7),
    "BTC Bottom": (33, 4.1),
    "Maji": (47_994, -21.5),
    "HYPE Top": (35, 27.9),
}
PNL_30D = {"BTC Short": 12_963_425.19, "BTC Flip": 3_480_000.0, "BTC Bottom": 640_200.0, "Maji": -420_700.0, "HYPE Top": 9_120_000.0}

Holding = tuple[str, float, float]  # coin, signed notional USD at the start, leverage


class DemoSmartMoney:
    def __init__(self, wallets: Sequence[Wallet], rng: random.Random) -> None:
        self._wallets = wallets
        self._rng = rng
        self._holdings: dict[str, list[Holding]] = {}
        self._entries: dict[tuple[str, str], tuple[float, float]] = {}  # (address, coin) -> (size, entry price)

    def selection(self, now_ms: int) -> LeaderboardSelection:
        picked = build_selection([self._row(i) for i in range(COHORT_SIZE)], frozenset(), (), COHORT_SIZE, now_ms)
        # The last trader holds nothing, so the empty state shows too.
        self._holdings = {t.address: self._portfolio() for t in picked.cohort[:-1]} | {picked.cohort[-1].address: []}
        ranks = {
            w.address.lower(): LeaderboardRank(
                rank_pnl_30d=RANKS[w.label][0],
                of=LEADERBOARD_ROWS,
                percentile=percentile(RANKS[w.label][0], LEADERBOARD_ROWS),
                pnl_30d_usd=PNL_30D[w.label],
                roi_30d_pct=RANKS[w.label][1],
            )
            for w in self._wallets
            if w.label in RANKS
        }
        return replace(picked, candidates=CANDIDATES, ranks=ranks)

    def accounts(self, prices: Mapping[str, float], time_ms: int) -> dict[str, AccountSnapshot]:
        prices = {**EXTRA_PRICES, **prices}
        return {
            address: AccountSnapshot(
                {coin: self._position(address, coin, usd, leverage, prices[coin]) for coin, usd, leverage in holdings},
                1_000_000.0,
                time_ms,
            )
            for address, holdings in self._holdings.items()
        }

    def _row(self, index: int) -> LeaderboardRow:
        roi = 4.02 * 0.9**index
        account_value = self._rng.uniform(1.2e6, 9e6)
        month_pnl = account_value * roi / (1 + roi)
        address = f"0x{self._rng.getrandbits(160):040x}"
        all_time = month_pnl * self._rng.uniform(1.6, 4.0)
        return LeaderboardRow(address, NAMES.get(index + 1), account_value, month_pnl, roi, month_pnl * 60, all_time)

    def _portfolio(self) -> list[Holding]:
        holdings = []
        for coin, (holders, long_share, typical) in CROWD.items():
            if self._rng.random() < holders:
                side = 1 if self._rng.random() < long_share else -1
                holdings.append((coin, side * typical * self._rng.uniform(0.3, 1.8), self._rng.choice((3, 5, 10))))
        return holdings

    def _position(self, address: str, coin: str, usd: float, leverage: float, price: float) -> Position:
        size, entry = self._entries.setdefault((address, coin), (usd / price, price))
        liquidation = entry * (1 - (1 / leverage - 0.01) * (1 if size > 0 else -1))
        value = abs(size) * price
        return Position(coin, size, entry, value, size * (price - entry), liquidation, leverage, value / leverage)
