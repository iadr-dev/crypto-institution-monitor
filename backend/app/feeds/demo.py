"""Demo feed: simulated prices and whale activity, for trying the app without the live API.

It drives the same Tracker entry points as the live feed, so alerts, the action log, the
dashboard and Telegram all behave exactly as in production.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import math
import random
from dataclasses import dataclass

from app.domain.actions import DAY_MS, classify_position_change
from app.domain.history import CANDLE_INTERVAL_MS
from app.feeds.demo_smart import DemoSmartMoney
from app.domain.models import (
    AccountSnapshot,
    Action,
    ActionKind,
    BookLevel,
    Candle,
    MarketContext,
    OpenOrder,
    OrderBook,
    OrderKind,
    OrderSide,
    Position,
    TrackRecord,
)
from app.services.tracker import Tracker, now_ms

log = logging.getLogger(__name__)

TICK_S = 1.0
EVENT_EVERY_TICKS = (15, 40)
START_PRICES = {"BTC": 87_000.0, "ETH": 2_950.0, "HYPE": 26.0, "SOL": 125.0}
SEED_TRADE_SIZE = {"BTC": 25.0, "ETH": 800.0, "HYPE": 40_000.0, "SOL": 9_000.0}
DEMO_MAX_LEVERAGE = {"BTC": 40, "ETH": 25, "SOL": 20, "HYPE": 10}  # matches Hyperliquid meta
VOLATILITY = {"BTC": 0.0012, "ETH": 0.0016, "HYPE": 0.003, "SOL": 0.002}
MARK_NOISE = 0.0001  # the exchange mark trails the book mid by a hair

# coin -> (hourly funding fraction, open interest in coins, mark premium over oracle, 24h volume USD).
# Mixed funding signs so both "pays" and "receives" show up.
MARKET = {
    "BTC": (0.0000125, 48_700.0, -0.00035, 1.82e9),
    "ETH": (-0.00002, 1_900_000.0, 0.0002, 9.4e8),
    "HYPE": (0.00005, 38_000_000.0, 0.0006, 4.1e8),
    "SOL": (-0.00001, 9_000_000.0, -0.0001, 2.6e8),
}
# coin -> (USD resting per book level, spacing between levels in bps). SOL and HYPE are thin: $1M cannot fill.
BOOK_DEPTH = {"BTC": (400_000.0, 0.2), "ETH": (150_000.0, 0.5), "SOL": (40_000.0, 1.5), "HYPE": (20_000.0, 3.0)}
BOOK_LEVELS = 20
# coin -> price change over the past 24h that the fake candles show: BTC rose (longs got safer, the short
# riskier), ETH fell, SOL rose (the closest position of Maji, a short, got riskier), HYPE went nowhere.
CANDLE_DRIFT = {"BTC": 0.035, "ETH": -0.03, "HYPE": 0.0, "SOL": 0.03}
CANDLE_WIGGLE = 0.006
CANDLE_EVERY_TICKS = 30
MARKET_EVERY_TICKS = 30
BOOK_EVERY_TICKS = 5
TRACK_EVERY_TICKS = 60
PHASE_EVERY_TICKS = 30
COHORT_EVERY_TICKS = 10
BTC_SHORT, BTC_FLIP, BTC_BOTTOM = "BTC Short", "BTC Flip", "BTC Bottom"
BTC_WALLET_SIZE = {BTC_SHORT: 450.0, BTC_FLIP: 310.0, BTC_BOTTOM: 520.0}
# BTC wallet stances over time (short, flip, bottom): cycles through every consensus state.
CONSENSUS_PHASES = ((-1, 1, 1), (1, 1, 1), (-1, 1, 1), (-1, -1, -1), (0, 0, 0))
# (probability weight, crossed share of notional, twap, (min fills, max fills))
EXECUTION_MIX = {
    "taker": (4, 0.95, False, (1, 14)),
    "maker": (2, 0.05, False, (1, 6)),
    "mixed": (2, 0.5, False, (2, 9)),
    "twap": (1, 0.6, True, (30, 120)),
}
# wallet label -> (7d pnl, 30d pnl, all-time pnl, 30d volume, win rate % or None, closed orders 30d)
TRACKS = {
    BTC_SHORT: (-876_940.0, 12_963_425.19, 40_123_456.0, 16_262_600.77, 58.3, 24),
    BTC_FLIP: (1_204_000.0, 3_480_000.0, 9_870_000.0, 88_500_000.0, 61.5, 78),
    BTC_BOTTOM: (-310_500.0, 640_200.0, 22_750_000.0, 41_300_000.0, 47.2, 36),
    "Maji": (88_300.0, -420_700.0, 1_950_000.0, 12_400_000.0, 44.0, 91),
    "ETH New": (0.0, 0.0, 0.0, 0.0, None, 0),
    "HYPE Top": (2_650_000.0, 9_120_000.0, 14_300_000.0, 63_900_000.0, 66.7, 15),
}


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
    BTC_SHORT: [_SimPosition("BTC", -450.0, 89_500.0, 8)],
    BTC_FLIP: [_SimPosition("BTC", 310.0, 84_200.0, 10)],
    BTC_BOTTOM: [_SimPosition("BTC", 520.0, 79_000.0, 5)],
    "Maji": [_SimPosition("ETH", 4_200.0, 2_700.0, 4), _SimPosition("SOL", -9_000.0, 120.0, 6)],
    "ETH New": [],
    "HYPE Top": [_SimPosition("HYPE", 820_000.0, 28.5, 9)],
}


class DemoFeed:
    def __init__(self, tracker: Tracker, seed: int | None = None) -> None:
        self._tracker = tracker
        self._rng = random.Random(seed)
        self._prices = dict(START_PRICES)
        self._marks = dict(START_PRICES)
        self._books = {w.address: [_SimPosition(**vars(p)) for p in _SEED.get(w.label, [])] for w in tracker.wallets}
        self._refs = itertools.count(1)
        self._started_ms = now_ms()
        self._smart = DemoSmartMoney(tracker.wallets, self._rng)

    async def run(self) -> None:
        log.info("DEMO MODE: serving simulated data, no Hyperliquid API calls are made")
        self._tracker.set_feed_status("demo", connected=True)
        self._seed_history()
        self._tracker.apply_leaderboard(self._smart.selection(now_ms()))
        next_event = self._rng.randint(*EVENT_EVERY_TICKS)
        for tick in itertools.count():
            self._walk_prices()
            self._liquidate_breached()
            if tick == next_event:
                self._random_event()
                next_event = tick + self._rng.randint(*EVENT_EVERY_TICKS)
            if tick and tick % PHASE_EVERY_TICKS == 0:
                self._apply_consensus_phase(CONSENSUS_PHASES[(tick // PHASE_EVERY_TICKS) % len(CONSENSUS_PHASES)])
            self._publish()
            self._publish_periodic(tick)
            await asyncio.sleep(TICK_S)

    def _publish_periodic(self, tick: int) -> None:
        """Slow-moving context on its own cadence, like the live feed's REST loops."""
        schedule = (
            (CANDLE_EVERY_TICKS, self._publish_candles),
            (MARKET_EVERY_TICKS, self._publish_market),
            (BOOK_EVERY_TICKS, self._publish_books),
            (TRACK_EVERY_TICKS, self._publish_tracks),
            (COHORT_EVERY_TICKS, self._publish_cohort),
        )
        for every, publish in schedule:
            if tick % every == 0:
                publish()

    def _walk_prices(self) -> None:
        for coin, price in self._prices.items():
            self._prices[coin] = price * (1 + self._rng.gauss(0, VOLATILITY[coin]))
        marks = {coin: price * (1 + self._rng.gauss(0, MARK_NOISE)) for coin, price in self._prices.items()}
        self._marks = marks
        self._tracker.apply_quotes(marks, self._prices)
        self._tracker.record_message()

    def _publish(self) -> None:
        time_ms = now_ms()
        for address, book in self._books.items():
            positions = {p.coin: self._to_position(p) for p in book}
            equity = sum(p.margin_used + p.unrealized_pnl for p in positions.values()) + 250_000
            self._tracker.apply_account(address, AccountSnapshot(positions, equity, time_ms))
            self._tracker.apply_orders(address, self._exit_orders(address, book))

    def _publish_candles(self) -> None:
        """A day of closes that leads up to the current price: a steady drift plus a fixed, repeatable wiggle."""
        time_ms = now_ms()
        count = DAY_MS // CANDLE_INTERVAL_MS
        for coin, price in self._prices.items():
            candles = []
            for i in range(count):
                ago = (count - i) / count  # 1 at the oldest candle, approaching 0 at the newest
                wiggle = CANDLE_WIGGLE * (math.sin(i * 0.7) + 0.5 * math.sin(i * 1.9))
                close = price * (1 - CANDLE_DRIFT[coin] * ago + wiggle * math.sin(math.pi * ago))
                # +1s keeps the oldest close inside the 24h window at render time
                candles.append(Candle(time_ms - (count - i) * CANDLE_INTERVAL_MS + 1000, close))
            self._tracker.apply_candles(coin, candles)

    def _publish_market(self) -> None:
        contexts = {}
        for coin, (funding, open_interest, premium, volume) in MARKET.items():
            mark = self._marks[coin]
            drift = 1 + self._rng.gauss(0, 0.02)
            contexts[coin] = MarketContext(
                funding * drift, open_interest * drift, mark / (1 + premium), volume * drift, DEMO_MAX_LEVERAGE.get(coin, 10)
            )
        self._tracker.apply_market(contexts)

    def _publish_books(self) -> None:
        for coin in self._tracker.watched_coins:
            self._tracker.apply_book(self._order_book(coin))

    def _publish_tracks(self) -> None:
        for wallet in self._tracker.wallets:
            pnl_7d, pnl_30d, pnl_all, volume, win_rate, closed = TRACKS[wallet.label]
            self._tracker.apply_track_record(
                wallet.address, TrackRecord(pnl_7d, pnl_30d, pnl_all, volume, win_rate, closed, now_ms())
            )

    def _publish_cohort(self) -> None:
        for address, account in self._smart.accounts(self._prices, now_ms()).items():
            self._tracker.apply_cohort_account(address, account)

    def _order_book(self, coin: str) -> OrderBook:
        mid = self._prices[coin]
        level_usd, step_bps = BOOK_DEPTH[coin]
        half_spread = step_bps / 2 / 10_000

        def side(sign: int) -> tuple[BookLevel, ...]:
            levels = []
            for i in range(BOOK_LEVELS):
                px = mid * (1 + sign * (half_spread + i * step_bps / 10_000))
                levels.append(BookLevel(px, level_usd * self._rng.uniform(0.8, 1.2) / px))
            return tuple(levels)

        return OrderBook(coin, bids=side(-1), asks=side(1), time_ms=now_ms())

    def _exit_orders(self, address: str, book: list[_SimPosition]) -> list[OpenOrder]:
        """A stop loss and a take profit per position; the BTC Short wallet also trails its stop, like the real one."""
        label = self._tracker.wallet(address).label
        placed = self._started_ms - 2 * 3_600_000
        orders: list[OpenOrder] = []
        for sim in book:
            sign = 1 if sim.size > 0 else -1
            exit_side = OrderSide.SELL if sign > 0 else OrderSide.BUY
            stop = sim.entry * (1 - sign * (1 / sim.leverage - 0.01) * 0.55)
            target = sim.entry * (1 + sign * 0.18)
            size = abs(sim.size)
            orders.append(OpenOrder(sim.coin, exit_side, size, OrderKind.STOP_LOSS, stop, None, True, f"Price {'below' if sign > 0 else 'above'} {stop:.0f}", placed))
            orders.append(OpenOrder(sim.coin, exit_side, size, OrderKind.TAKE_PROFIT, target, None, True, f"Price {'above' if sign > 0 else 'below'} {target:.0f}", placed))
            if label == BTC_SHORT and sim.coin == "BTC":
                activation = sim.entry * 0.7
                orders.append(OpenOrder(sim.coin, exit_side, size, OrderKind.TRAILING_STOP, None, activation * 1.1, True, f"Activation below {activation:.0f}, retracement 0.5%, best waiting", placed))
        return orders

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
        for wallet, (kind, coin, hours_ago, style) in zip(
            self._tracker.wallets,
            [
                (ActionKind.ADDED, "BTC", 2, "taker"),
                (ActionKind.FLIPPED, "BTC", 5, "twap"),
                (ActionKind.OPENED, "BTC", 9, "maker"),
                (ActionKind.DEPOSIT, None, 14, "taker"),
                (ActionKind.CLOSED, "ETH", 20, "mixed"),
                (ActionKind.REDUCED, "HYPE", 1, "taker"),
            ],
            strict=False,
        ):
            price = self._prices.get(coin or "", 1.0)
            size = SEED_TRADE_SIZE.get(coin or "", 0.0)
            usd = 1_500_000.0 if coin is None else size * price
            time_ms = now_ms() - hours_ago * hour
            if coin is None:
                action = Action(kind, time_ms, self._ref(), usd)
            else:
                action = self._trade_action(kind, time_ms, coin, size, style)
            self._tracker.apply_actions(wallet.address, [action])

    def _trade_action(self, kind: ActionKind, time_ms: int, coin: str, size: float, style: str | None = None) -> Action:
        style = style or self._rng.choices(list(EXECUTION_MIX), [m[0] for m in EXECUTION_MIX.values()])[0]
        _, crossed_share, twap, (low, high) = EXECUTION_MIX[style]
        usd = size * self._prices[coin]
        return Action(
            kind, time_ms, self._ref(), usd, coin, size,
            crossed_usd=usd * crossed_share, twap=twap, fills=self._rng.randint(low, high),
        )

    def _apply_consensus_phase(self, phase: tuple[int, ...]) -> None:
        """Move the three BTC wallets to the phase's stances so the UI sees every consensus state."""
        for label, target in zip(BTC_WALLET_SIZE, phase, strict=True):
            wallet = next(w for w in self._tracker.wallets if w.label == label)
            book = self._books[wallet.address]
            current = next((p for p in book if p.coin == "BTC"), None)
            before = current.size if current else 0.0
            if target * before > 0:
                continue  # already on the right side
            if current:
                book.remove(current)
            after = 0.0
            if target:
                price = self._prices["BTC"]
                after = target * BTC_WALLET_SIZE[label]
                book.append(_SimPosition("BTC", after, price * (1 - target * 0.03), 8))
            self._record_trade(wallet.address, "BTC", before, after)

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

    def _liquidate_breached(self) -> None:
        """Like the exchange: a position whose mark crosses its liquidation price is closed."""
        for address, book in self._books.items():
            breached = [sim for sim in book if self._past_liquidation(sim)]
            for sim in breached:
                book.remove(sim)
                self._record_trade(address, sim.coin, sim.size, 0.0)

    def _past_liquidation(self, sim: _SimPosition) -> bool:
        mark = self._marks.get(sim.coin, self._prices[sim.coin])
        liq = sim.liquidation_price()
        return (sim.size > 0 and mark <= liq) or (sim.size < 0 and mark >= liq)

    def _record_trade(self, address: str, coin: str, before: float, after: float) -> None:
        kind = classify_position_change(before, after)
        if kind is None:
            return
        self._tracker.apply_actions(address, [self._trade_action(kind, now_ms(), coin, abs(after - before))])

    def _ref(self) -> str:
        return f"demo:{next(self._refs)}"
