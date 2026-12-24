"""Single in-memory source of truth for wallet state.

Feeds (live or demo) write parsed domain objects in; the API and Telegram bot read views out.
Every state change bumps `version`; readers await `wait_for_change` instead of polling, and the
rendered dashboard is cached per version so any number of browser clients cost one render.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import ChainMap
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, replace

from app.domain.actions import ActionLog
from app.domain.alerts import POSITION_ALERTS, Alert, AlertEngine
from app.domain.consensus import btc_consensus
from app.domain.models import (
    AccountSnapshot,
    Action,
    ActionKind,
    Candle,
    MarketContext,
    OpenOrder,
    OrderBook,
    TrackRecord,
    Wallet,
)
from app.domain.risk import liquidation_distance_pct
from app.domain.smart_money import LeaderboardSelection
from app.domain.views import (
    DashboardView,
    FeedStatus,
    ViewContext,
    build_action_view,
    build_position_view,
    build_smart_money_view,
    build_wallet_view,
    liquidation_sort_key,
    mark_price_for,
)

log = logging.getLogger(__name__)

AlertSink = Callable[[Alert], None]
ACTION_LOG_LIMIT = 200
TRADE_LOOKBACK_MS = 10 * 60 * 1000  # how far back an alert looks for the fills that caused it
_TRADES = frozenset({ActionKind.OPENED, ActionKind.ADDED, ActionKind.REDUCED, ActionKind.CLOSED, ActionKind.FLIPPED})


def now_ms() -> int:
    return int(time.time() * 1000)


class Tracker:
    def __init__(self, wallets: Sequence[Wallet], alert_engine: AlertEngine) -> None:
        self.wallets: tuple[Wallet, ...] = tuple(wallets)
        self._by_address = {w.address.lower(): w for w in wallets}
        self._engine = alert_engine
        self._alert_sinks: list[AlertSink] = []
        self._accounts: dict[str, AccountSnapshot] = {}
        self._logs = {w.address: ActionLog() for w in wallets}
        self._marks: dict[str, float] = {}
        self._mids: dict[str, float] = {}
        self._market: dict[str, MarketContext] = {}
        self._books: dict[str, OrderBook] = {}
        self._orders: dict[str, tuple[OpenOrder, ...]] = {}
        self._tracks: dict[str, TrackRecord] = {}
        self._candles: dict[str, tuple[Candle, ...]] = {}  # by coin, shared by every wallet holding it
        self._leaderboard: LeaderboardSelection | None = None
        self._cohort_accounts: dict[str, AccountSnapshot] = {}  # by cohort wallet address
        self._feed = FeedStatus(mode="connecting", connected=False, last_message_ms=None)
        self._version = 0
        self._changed = asyncio.Event()
        self._cache: tuple[int, DashboardView, str] | None = None

    # --- wiring -------------------------------------------------------------------------------

    def add_alert_sink(self, sink: AlertSink) -> None:
        self._alert_sinks.append(sink)

    def wallet(self, address: str) -> Wallet | None:
        return self._by_address.get(address.lower())

    # --- writes (called by feeds) -------------------------------------------------------------

    def apply_account(self, address: str, snapshot: AccountSnapshot) -> None:
        wallet = self.wallet(address)
        if wallet is None:
            return
        previous = self._accounts.get(wallet.address)
        if previous is not None and snapshot.time_ms < previous.time_ms:
            return  # stale (e.g. a slow REST reply racing a websocket push)
        self._accounts[wallet.address] = snapshot
        alerts = self._engine.on_account(wallet, snapshot, ChainMap(self._marks, self._mids))
        self._emit(self._enrich(wallet, alert) for alert in alerts)
        self._check_liquidation(wallet)
        self._touch()

    def apply_quotes(self, marks: Mapping[str, float], mids: Mapping[str, float]) -> None:
        watched = self.watched_coins
        changed = {
            c
            for c in watched
            if (c in marks and marks[c] != self._marks.get(c)) or (c in mids and mids[c] != self._mids.get(c))
        }
        self._marks.update(marks)
        self._mids.update(mids)
        if not changed:
            return
        for wallet in self.wallets:
            account = self._accounts.get(wallet.address)
            if account and changed & account.positions.keys():
                self._check_liquidation(wallet)
        self._touch()

    def apply_market(self, contexts: Mapping[str, MarketContext]) -> None:
        changed = any(contexts.get(c) != self._market.get(c) for c in self.watched_coins)
        self._market.update(contexts)
        if changed:
            self._touch()

    def apply_book(self, book: OrderBook) -> None:
        self._books[book.coin] = book
        self._touch()

    def apply_candles(self, coin: str, candles: Iterable[Candle]) -> None:
        """Replace a coin's 24h candles: every fetch returns the whole window."""
        snapshot = tuple(candles)
        if snapshot != self._candles.get(coin):
            self._candles[coin] = snapshot
            self._touch()

    def apply_orders(self, address: str, orders: Iterable[OpenOrder]) -> None:
        """Replace the wallet's open orders: the exchange always sends the full list."""
        wallet = self.wallet(address)
        if wallet is None:
            return
        snapshot = tuple(orders)
        if snapshot != self._orders.get(wallet.address):
            self._orders[wallet.address] = snapshot
            self._touch()

    def apply_track_record(self, address: str, record: TrackRecord) -> None:
        wallet = self.wallet(address)
        if wallet is None:
            return
        self._tracks[wallet.address] = record
        self._touch()

    def apply_leaderboard(self, selection: LeaderboardSelection) -> None:
        """Replace the cohort; positions of wallets that dropped out are forgotten."""
        self._leaderboard = selection
        members = set(self.cohort_addresses)
        self._cohort_accounts = {a: s for a, s in self._cohort_accounts.items() if a in members}
        self._touch()

    def apply_cohort_account(self, address: str, snapshot: AccountSnapshot) -> None:
        """Positions of a cohort wallet. Read-only: no action log, no alerts."""
        if address not in self.cohort_addresses:
            return
        self._cohort_accounts[address] = snapshot
        self._touch()

    def apply_actions(self, address: str, actions: Iterable[Action]) -> None:
        wallet = self.wallet(address)
        if wallet is None:
            return
        fresh = self._logs[wallet.address].add(actions, now_ms())
        if fresh:
            self._emit(self._engine.on_new_actions(wallet, fresh))
            self._touch()

    def set_feed_status(self, mode: str, connected: bool) -> None:
        if (mode, connected) != (self._feed.mode, self._feed.connected):
            log.info("Feed status: %s (connected=%s)", mode, connected)
            self._feed = FeedStatus(mode=mode, connected=connected, last_message_ms=self._feed.last_message_ms)
            self._touch()

    def record_message(self) -> None:
        self._feed = FeedStatus(self._feed.mode, self._feed.connected, last_message_ms=now_ms())

    # --- reads --------------------------------------------------------------------------------

    @property
    def version(self) -> int:
        return self._version

    @property
    def feed(self) -> FeedStatus:
        return self._feed

    @property
    def watched_coins(self) -> frozenset[str]:
        """Coins with an open position in any tracked wallet."""
        return frozenset(coin for account in self._accounts.values() for coin in account.positions)

    @property
    def cohort_addresses(self) -> tuple[str, ...]:
        return tuple(trader.address for trader in self._leaderboard.cohort) if self._leaderboard else ()

    async def wait_for_change(self, since_version: int) -> int:
        while self._version == since_version:
            await self._changed.wait()
        return self._version

    def dashboard(self) -> DashboardView:
        return self._render()[0]

    def dashboard_json(self) -> str:
        return self._render()[1]

    # --- internals ----------------------------------------------------------------------------

    def _render(self) -> tuple[DashboardView, str]:
        if self._cache is not None and self._cache[0] == self._version:
            return self._cache[1], self._cache[2]
        current = now_ms()
        ctx = self._view_context()
        wallet_views, action_views = [], []
        for wallet in self.wallets:
            recent = self._logs[wallet.address].recent(current)
            wallet_views.append(build_wallet_view(wallet, self._accounts.get(wallet.address), ctx, recent))
            action_views += (build_action_view(wallet, a) for a in recent)
        action_views.sort(key=lambda a: a.time_ms, reverse=True)
        wallet_views.sort(key=liquidation_sort_key)
        view = DashboardView(
            generated_at_ms=current,
            feed=self._feed,
            wallets=wallet_views,
            actions=action_views[:ACTION_LOG_LIMIT],
            btc_consensus=btc_consensus(wallet_views),
            smart_money=build_smart_money_view(self._leaderboard, self._cohort_accounts, ctx)
            if self._leaderboard
            else None,
        )
        payload = json.dumps(asdict(view), separators=(",", ":"))
        self._cache = (self._version, view, payload)
        return view, payload

    def _view_context(self) -> ViewContext:
        ranks = self._leaderboard.ranks if self._leaderboard else {}
        return ViewContext(
            self._marks, self._mids, self._market, self._books, self._orders, self._tracks, self._candles, now_ms(), ranks
        )

    def _enrich(self, wallet: Wallet, alert: Alert) -> Alert:
        """Attach what a trader needs beside the bare change: the position's live view and the fills behind it."""
        if alert.kind not in POSITION_ALERTS or alert.coin is None:
            return alert
        account = self._accounts.get(wallet.address)
        position = account.positions.get(alert.coin) if account else None
        view = (
            build_position_view(position, self._view_context(), self._orders.get(wallet.address, ()))
            if position
            else None
        )
        trade = next(
            (
                build_action_view(wallet, a)
                for a in self._logs[wallet.address].recent(now_ms())
                if a.coin == alert.coin and a.kind in _TRADES and a.time_ms >= alert.time_ms - TRADE_LOOKBACK_MS
            ),
            None,
        )
        return replace(alert, position=view, trade=trade)

    def _check_liquidation(self, wallet: Wallet) -> None:
        account = self._accounts.get(wallet.address)
        if account is None:
            return
        ctx = self._view_context()
        for position in account.positions.values():
            mark = mark_price_for(position, ctx)
            distance = liquidation_distance_pct(position.side, mark, position.liquidation_price)
            alert = self._engine.on_liquidation_distance(wallet, position, distance, now_ms())
            if alert:
                self._emit([alert])

    def _emit(self, alerts: Iterable[Alert]) -> None:
        for alert in alerts:
            log.info("Alert %s %s %s", alert.kind, alert.wallet.label, alert.coin or "")
            for sink in self._alert_sinks:
                try:
                    sink(alert)
                except Exception:  # a broken sink must never stall the data path
                    log.exception("Alert sink failed")

    def _touch(self) -> None:
        self._version += 1
        self._changed.set()
        self._changed = asyncio.Event()
