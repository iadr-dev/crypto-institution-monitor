"""Demo feed: simulated prices and whale activity, for trying the app without the live API.

It drives the same Tracker entry points as the live feed, so alerts, the action log, the
dashboard and Telegram all behave exactly as in production.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import random
from dataclasses import dataclass

from app.domain.actions import classify_position_change
from app.domain.models import AccountSnapshot, Action, ActionKind, Position
from app.services.tracker import Tracker, now_ms

log = logging.getLogger(__name__)

TICK_S = 1.0
EVENT_EVERY_TICKS = (15, 40)
START_PRICES = {"BTC": 87_000.0, "ETH": 2_950.0, "HYPE": 26.0, "SOL": 125.0}
SEED_TRADE_SIZE = {"BTC": 25.0, "ETH": 800.0, "HYPE": 40_000.0, "SOL": 9_000.0}
VOLATILITY = {"BTC": 0.0012, "ETH": 0.0016, "HYPE": 0.003, "SOL": 0.002}


@dataclass
class _SimPosition:
    coin: str
    size: float
    entry: float
    leverage: float

    def liquidation_price(self) -> float:
        # Isolated-margin approximation: liquidation at ~(1/leverage - maintenance) adverse move.
        move = 1 / self.leverage - 0.01
        return self.entry * (1 - move) if self.size > 0 else self.entry * (1 + move)


# Opening book per wallet label, chosen so the risk colours and sorting are all exercised.
_SEED: dict[str, list[_SimPosition]] = {
    "BTC Short": [_SimPosition("BTC", -450.0, 89_500.0, 8)],
    "BTC Flip": [_SimPosition("BTC", 310.0, 84_200.0, 10)],
    "BTC Bottom": [_SimPosition("BTC", 520.0, 79_000.0, 5)],
    "Maji": [_SimPosition("ETH", 4_200.0, 2_700.0, 4), _SimPosition("SOL", -9_000.0, 120.0, 6)],
    "ETH New": [],
    "HYPE Top": [_SimPosition("HYPE", 820_000.0, 28.5, 9)],
}


class DemoFeed:
    def __init__(self, tracker: Tracker, seed: int | None = None) -> None:
        self._tracker = tracker
        self._rng = random.Random(seed)
        self._prices = dict(START_PRICES)
        self._books = {w.address: [_SimPosition(**vars(p)) for p in _SEED.get(w.label, [])] for w in tracker.wallets}
        self._refs = itertools.count(1)

    async def run(self) -> None:
        log.info("DEMO MODE: serving simulated data, no Hyperliquid API calls are made")
        self._tracker.set_feed_status("demo", connected=True)
        self._seed_history()
        next_event = self._rng.randint(*EVENT_EVERY_TICKS)
        for tick in itertools.count():
            self._walk_prices()
            if tick == next_event:
                self._random_event()
                next_event = tick + self._rng.randint(*EVENT_EVERY_TICKS)
            self._publish()
            await asyncio.sleep(TICK_S)

    def _walk_prices(self) -> None:
        for coin, price in self._prices.items():
            self._prices[coin] = price * (1 + self._rng.gauss(0, VOLATILITY[coin]))
        self._tracker.apply_mids(self._prices)
        self._tracker.record_message()

    def _publish(self) -> None:
        time_ms = now_ms()
        for address, book in self._books.items():
            positions = {p.coin: self._to_position(p) for p in book}
            equity = sum(p.margin_used + p.unrealized_pnl for p in positions.values()) + 250_000
            self._tracker.apply_account(address, AccountSnapshot(positions, equity, time_ms))

    def _to_position(self, sim: _SimPosition) -> Position:
        mark = self._prices[sim.coin]
        value = abs(sim.size) * mark
        return Position(
            coin=sim.coin,
            size=sim.size,
            entry_price=sim.entry,
            position_value=value,
            unrealized_pnl=sim.size * (mark - sim.entry),
            liquidation_price=sim.liquidation_price(),
            leverage=sim.leverage,
            margin_used=value / sim.leverage,
        )

    def _seed_history(self) -> None:
        """A few plausible actions from the past day so the log is not empty on first load."""
        hour = 3_600_000
        for wallet, (kind, coin, hours_ago) in zip(
            self._tracker.wallets,
            [
                (ActionKind.ADDED, "BTC", 2),
                (ActionKind.FLIPPED, "BTC", 5),
                (ActionKind.OPENED, "BTC", 9),
                (ActionKind.DEPOSIT, None, 14),
                (ActionKind.CLOSED, "ETH", 20),
                (ActionKind.REDUCED, "HYPE", 1),
            ],
            strict=False,
        ):
            price = self._prices.get(coin or "", 1.0)
            size = SEED_TRADE_SIZE.get(coin or "", 0.0)
            usd = 1_500_000.0 if coin is None else size * price
            action = Action(kind, now_ms() - hours_ago * hour, self._ref(), usd, coin, None if coin is None else size)
            self._tracker.apply_actions(wallet.address, [action])

    def _random_event(self) -> None:
        wallet = self._rng.choice(self._tracker.wallets)
        book = self._books[wallet.address]
        roll = self._rng.random()
        if roll < 0.2:
            kind = ActionKind.DEPOSIT if self._rng.random() < 0.6 else ActionKind.WITHDRAWAL
            amount = self._rng.choice([120_000, 400_000, 1_250_000, 3_000_000])
            self._tracker.apply_actions(wallet.address, [Action(kind, now_ms(), self._ref(), amount)])
            return
        if not book:
            coin = self._rng.choice(list(self._prices))
            side = self._rng.choice([1, -1])
            book.append(_SimPosition(coin, side * 2_000_000 / self._prices[coin], self._prices[coin], 10))
            self._record_trade(wallet.address, book[-1].coin, 0.0, book[-1].size)
            return
        position = self._rng.choice(book)
        before = position.size
        if roll < 0.45:
            position.size *= self._rng.uniform(1.15, 1.6)  # add
        elif roll < 0.7:
            position.size *= self._rng.uniform(0.4, 0.85)  # reduce
        elif roll < 0.85:
            position.size = -position.size * self._rng.uniform(0.5, 1.2)  # flip
            position.entry = self._prices[position.coin]
        else:
            position.size = 0.0  # close
            book.remove(position)
        self._record_trade(wallet.address, position.coin, before, position.size)

    def _record_trade(self, address: str, coin: str, before: float, after: float) -> None:
        kind = classify_position_change(before, after)
        if kind is None:
            return
        size = abs(after - before)
        action = Action(kind, now_ms(), self._ref(), size * self._prices[coin], coin, size)
        self._tracker.apply_actions(address, [action])

    def _ref(self) -> str:
        return f"demo:{next(self._refs)}"
