"""Live feed: websocket push for latency, REST for bootstrap, reconciliation, slow context and fallback.

Weight budget (rest_client WeightBudget 800/min, exchange limit 1200/min per IP, 6 wallets, ~4 coins held):
  * reconcile positions every 60 s (clearinghouseState, weight 2 each)         ~12/min
  * market context every 30 s (metaAndAssetCtxs, weight 20)                    ~40/min
  * order books every 15 s for held coins (l2Book, weight 2, ~4 coins)         ~32/min
  * 24h candles every 5 min for held coins (candleSnapshot, weight 20 + 1
    per 60 candles, one fetch per coin however many wallets hold it, ~4 coins) ~16/min
  * track record, one wallet every 2.5 min (portfolio 20 + fills 20 + 1 per
    20 fills, up to 2000 fills)                                               ~16-56/min
  * smart-money cohort positions every 60 s, one wallet at a time
    (clearinghouseState, weight 2 each, 30 wallets by default)                   ~60/min
  => websocket healthy: ~175-215 weight/min
  * websocket down: positions every 10 s (+60), fills + ledger + open orders every 60 s
    (6 x (20+20+20) = +360 incl. fill paging), marks arrive with the 30 s market refresh
  => worst case ~575-635 weight/min, still under the 800 budget, leaving headroom for restarts.
Exit orders and marks ride the websocket (openOrders per wallet, fastAssetCtxs): no REST weight.
The leaderboard and vault list (every 6 h) come from another host (stats_client) and cost no weight.
"""

from __future__ import annotations

import asyncio
import itertools
import logging
import time
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

from app.domain.actions import DAY_MS
from app.domain.history import CANDLE_INTERVAL
from app.domain.smart_money import LeaderboardSelection, build_selection
from app.hyperliquid.parsing import (
    parse_candles,
    parse_clearinghouse_state,
    parse_fast_asset_ctxs,
    parse_fill,
    parse_leaderboard,
    parse_ledger_update,
    parse_many,
    parse_market_contexts,
    parse_meta_quotes,
    parse_open_order,
    parse_order_book,
    parse_track_record,
    parse_vault_addresses,
)
from app.hyperliquid.rest_client import HyperliquidRestClient, HyperliquidUnavailable
from app.hyperliquid.stats_client import HyperliquidStatsClient
from app.hyperliquid.ws_client import HyperliquidStream, wallet_subscriptions
from app.services.tracker import Tracker, now_ms

log = logging.getLogger(__name__)

WS_HEALTHY_WITHIN_S = 20.0
HISTORY_POLL_INTERVAL_S = 60.0
MARKET_INTERVAL_S = 30.0
BOOK_INTERVAL_S = 15.0
CANDLE_REFRESH_S = 5 * 60.0
TRACK_INTERVAL_S = 15 * 60.0  # full refresh cycle; wallets are spread evenly across it
TRACK_WARMUP_GAP_S = 5.0  # gap between wallets on the first pass, so the dashboard fills quickly but never bursts
TRACK_WINDOW_MS = 30 * DAY_MS
LEADERBOARD_INTERVAL_S = 6 * 3600.0
LEADERBOARD_RETRY_S = 10 * 60.0
COHORT_CYCLE_S = 60.0  # every cohort wallet is read once per cycle, evenly spaced
COHORT_WAIT_S = 5.0  # while there is no cohort yet
_REFRESH_ERRORS = (HyperliquidUnavailable, KeyError, IndexError, TypeError, ValueError)


def _read_leaderboard(
    leaderboard: bytes, vaults: bytes, tracked: list[str], cohort_size: int, fetched_at_ms: int
) -> LeaderboardSelection:
    """CPU-bound (tens of MB of JSON): run it in a worker thread."""
    rows = parse_leaderboard(leaderboard)
    return build_selection(rows, parse_vault_addresses(vaults), tracked, cohort_size, fetched_at_ms)


class LiveFeed:
    def __init__(
        self,
        tracker: Tracker,
        rest: HyperliquidRestClient,
        ws_url: str,
        reconcile_interval_s: float = 60.0,
        fallback_interval_s: float = 10.0,
        *,
        stats: HyperliquidStatsClient | None = None,  # None: no leaderboard or smart-money cohort
        cohort_size: int = 30,
    ) -> None:
        self._tracker = tracker
        self._rest = rest
        self._stats = stats
        self._cohort_size = cohort_size
        self._addresses = [w.address for w in tracker.wallets]
        self._stream = HyperliquidStream(ws_url, wallet_subscriptions(self._addresses))
        self._reconcile_interval_s = reconcile_interval_s
        self._fallback_interval_s = fallback_interval_s
        self._last_ws_message = 0.0

    async def run(self) -> None:
        await self._bootstrap()
        async with asyncio.TaskGroup() as group:
            group.create_task(self._consume_stream())
            group.create_task(self._poll_loop())
            group.create_task(self._every(MARKET_INTERVAL_S, self._refresh_market, "market context", run_first=False))
            group.create_task(self._every(BOOK_INTERVAL_S, self._refresh_books, "order books"))
            group.create_task(self._every(CANDLE_REFRESH_S, self._refresh_candles, "candles"))
            group.create_task(self._track_loop())
            if self._stats:
                group.create_task(self._leaderboard_loop(self._stats))
                group.create_task(self._cohort_loop())

    # --- websocket ----------------------------------------------------------------------------

    @property
    def _ws_healthy(self) -> bool:
        return time.monotonic() - self._last_ws_message < WS_HEALTHY_WITHIN_S

    async def _consume_stream(self) -> None:
        async for channel, data in self._stream.messages():
            self._last_ws_message = time.monotonic()
            self._tracker.record_message()
            self._tracker.set_feed_status("live", connected=True)
            try:
                self._dispatch(channel, data)
            except (KeyError, TypeError, ValueError):
                log.exception("Could not handle %s message", channel)

    def _dispatch(self, channel: str, data: Any) -> None:
        match channel:
            case "fastAssetCtxs":
                self._tracker.apply_quotes(*parse_fast_asset_ctxs(data))
            case "clearinghouseState":
                self._tracker.apply_account(data["user"], parse_clearinghouse_state(data["clearinghouseState"]))
            case "userFills":
                self._tracker.apply_actions(data["user"], parse_many(data.get("fills", ()), parse_fill))
            case "userNonFundingLedgerUpdates":
                user = data["user"]
                updates = data.get("nonFundingLedgerUpdates", ())
                self._tracker.apply_actions(user, parse_many(updates, partial(parse_ledger_update, address=user)))
            case "openOrders":
                if not data.get("dex"):  # default dex only
                    self._tracker.apply_orders(data["user"], parse_many(data.get("orders", ()), parse_open_order))
            case "error":
                log.error("Websocket error message: %s", data)

    # --- REST ---------------------------------------------------------------------------------

    async def _bootstrap(self) -> None:
        """Load positions and the last 24h of actions before the first websocket push."""
        while True:
            try:
                await self._refresh_positions()
                await self._refresh_market()
                await self._refresh_orders()
                await self._refresh_history()
                log.info("Bootstrap complete for %d wallets", len(self._addresses))
                return
            except HyperliquidUnavailable:
                log.exception("Bootstrap failed, retrying in 15s")
                self._tracker.set_feed_status("connecting", connected=False)
                await asyncio.sleep(15)

    async def _poll_loop(self) -> None:
        last_positions = last_history = time.monotonic()
        while True:
            await asyncio.sleep(1)
            now = time.monotonic()
            healthy = self._ws_healthy
            interval = self._reconcile_interval_s if healthy else self._fallback_interval_s
            try:
                if now - last_positions >= interval:
                    last_positions = now
                    await self._refresh_positions()
                    if not healthy:
                        self._tracker.record_message()
                        self._tracker.set_feed_status("rest-fallback", connected=True)
                if not healthy and now - last_history >= HISTORY_POLL_INTERVAL_S:
                    last_history = now
                    await self._refresh_orders()
                    await self._refresh_history()
            except HyperliquidUnavailable:
                log.exception("REST poll failed")
                self._tracker.set_feed_status("rest-fallback", connected=False)

    async def _refresh_positions(self) -> None:
        states = await asyncio.gather(*(self._rest.clearinghouse_state(a) for a in self._addresses))
        for address, state in zip(self._addresses, states, strict=True):
            self._tracker.apply_account(address, parse_clearinghouse_state(state))

    async def _refresh_history(self) -> None:
        since = now_ms() - DAY_MS
        for address in self._addresses:
            fills = await self._rest.user_fills_by_time(address, since)
            ledger = await self._rest.ledger_updates(address, since)
            self._tracker.apply_actions(address, parse_many(fills, parse_fill))
            self._tracker.apply_actions(address, parse_many(ledger, partial(parse_ledger_update, address=address)))

    async def _refresh_market(self) -> None:
        raw = await self._rest.meta_and_asset_ctxs()
        self._tracker.apply_market(parse_market_contexts(raw))
        if not self._ws_healthy:  # websocket quotes are fresher; REST only fills in while it is down or not yet connected
            self._tracker.apply_quotes(*parse_meta_quotes(raw))

    async def _refresh_orders(self) -> None:
        orders = await asyncio.gather(*(self._rest.frontend_open_orders(a) for a in self._addresses))
        for address, raw in zip(self._addresses, orders, strict=True):
            self._tracker.apply_orders(address, parse_many(raw, parse_open_order))

    async def _refresh_books(self) -> None:
        for coin in sorted(self._tracker.watched_coins):
            self._tracker.apply_book(parse_order_book(await self._rest.l2_book(coin)))

    async def _refresh_candles(self) -> None:
        end = now_ms()
        for coin in sorted(self._tracker.watched_coins):
            raw = await self._rest.candle_snapshot(coin, CANDLE_INTERVAL, end - DAY_MS, end)
            self._tracker.apply_candles(coin, parse_candles(raw))

    async def _refresh_track_record(self, address: str) -> None:
        since = now_ms() - TRACK_WINDOW_MS
        portfolio = await self._rest.portfolio(address)
        fills = [f for f in await self._rest.recent_fills(address) if int(f.get("time", 0)) >= since]
        self._tracker.apply_track_record(address, parse_track_record(portfolio, fills, now_ms()))

    async def _track_loop(self) -> None:
        """One wallet at a time: quick on the first pass, then evenly spread over TRACK_INTERVAL_S."""
        stagger = TRACK_INTERVAL_S / len(self._addresses)
        loaded: set[str] = set()
        for address in itertools.cycle(self._addresses):
            try:
                await self._refresh_track_record(address)
                loaded.add(address)
            except _REFRESH_ERRORS as exc:
                log.warning("Track record refresh failed for %s: %s", address, exc)
            await asyncio.sleep(stagger if len(loaded) == len(self._addresses) else TRACK_WARMUP_GAP_S)

    async def _refresh_leaderboard(self, stats: HyperliquidStatsClient) -> None:
        started = time.monotonic()
        fetched_at = now_ms()
        leaderboard = await stats.leaderboard()
        vaults = await stats.vaults()
        selection = await asyncio.to_thread(
            _read_leaderboard, leaderboard, vaults, self._addresses, self._cohort_size, fetched_at
        )
        self._tracker.apply_leaderboard(selection)
        log.info(
            "Leaderboard loaded in %.1fs: %d candidates, cohort of %d",
            time.monotonic() - started,
            selection.candidates,
            len(selection.cohort),
        )

    async def _leaderboard_loop(self, stats: HyperliquidStatsClient) -> None:
        while True:
            try:
                await self._refresh_leaderboard(stats)
                delay = LEADERBOARD_INTERVAL_S
            except _REFRESH_ERRORS as exc:
                log.warning("Leaderboard refresh failed: %s", exc)
                delay = LEADERBOARD_RETRY_S
            await asyncio.sleep(delay)

    async def _cohort_loop(self) -> None:
        while True:
            addresses = self._tracker.cohort_addresses
            if not addresses:
                await asyncio.sleep(COHORT_WAIT_S)
            for address in addresses:
                try:
                    state = await self._rest.clearinghouse_state(address)
                    self._tracker.apply_cohort_account(address, parse_clearinghouse_state(state))
                except _REFRESH_ERRORS as exc:
                    log.warning("Cohort positions failed for %s: %s", address, exc)
                await asyncio.sleep(COHORT_CYCLE_S / len(addresses))

    async def _every(
        self, interval_s: float, refresh: Callable[[], Awaitable[None]], label: str, run_first: bool = True
    ) -> None:
        """Run a slow-context refresh forever; one failed cycle is logged and the next one tries again."""
        if not run_first:
            await asyncio.sleep(interval_s)
        while True:
            try:
                await refresh()
            except _REFRESH_ERRORS as exc:
                log.warning("%s refresh failed: %s", label, exc)
            await asyncio.sleep(interval_s)
