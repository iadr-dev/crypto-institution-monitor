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
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict

from app.domain.actions import ActionLog
from app.domain.alerts import Alert, AlertEngine
from app.domain.models import AccountSnapshot, Action, Wallet
from app.domain.risk import liquidation_distance_pct
from app.domain.views import (
    DashboardView,
    FeedStatus,
    build_action_view,
    build_wallet_view,
    liquidation_sort_key,
    mark_price_for,
)

log = logging.getLogger(__name__)

AlertSink = Callable[[Alert], None]
ACTION_LOG_LIMIT = 200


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
        self._mids: dict[str, float] = {}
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
        self._emit(self._engine.on_account(wallet, snapshot, self._mids))
        self._check_liquidation(wallet)
        self._touch()

    def apply_mids(self, mids: Mapping[str, float]) -> None:
        watched = {coin for account in self._accounts.values() for coin in account.positions}
        changed = {c: mids[c] for c in watched if c in mids and mids[c] != self._mids.get(c)}
        self._mids.update(mids)
        if not changed:
            return
        for wallet in self.wallets:
            account = self._accounts.get(wallet.address)
            if account and changed.keys() & account.positions.keys():
                self._check_liquidation(wallet)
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
        wallet_views, action_views = [], []
        for wallet in self.wallets:
            recent = self._logs[wallet.address].recent(current)
            wallet_views.append(build_wallet_view(wallet, self._accounts.get(wallet.address), self._mids, recent))
            action_views += (build_action_view(wallet, a) for a in recent)
        action_views.sort(key=lambda a: a.time_ms, reverse=True)
        view = DashboardView(
            generated_at_ms=current,
            feed=self._feed,
            wallets=sorted(wallet_views, key=liquidation_sort_key),
            actions=action_views[:ACTION_LOG_LIMIT],
        )
        payload = json.dumps(asdict(view), separators=(",", ":"))
        self._cache = (self._version, view, payload)
        return view, payload

    def _check_liquidation(self, wallet: Wallet) -> None:
        account = self._accounts.get(wallet.address)
        if account is None:
            return
        for position in account.positions.values():
            mark = mark_price_for(position, self._mids)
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
