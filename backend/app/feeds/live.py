"""Live feed: websocket push for latency, REST for bootstrap, reconciliation and fallback.

Weight budget (limit 1200/min per IP, 6 wallets):
  * websocket healthy  -> reconcile positions every `reconcile_interval_s` (default 60 s): ~14 weight/min
  * websocket down     -> poll positions every `fallback_interval_s` (default 10 s): ~84 weight/min
                          plus fills + ledger every 60 s: ~240-300 weight/min
Worst case stays near a quarter of the limit, leaving room for restarts and other tools on the same IP.
"""

from __future__ import annotations

import asyncio
import logging
import time
from functools import partial
from typing import Any

from app.domain.actions import DAY_MS
from app.hyperliquid.parsing import (
    parse_clearinghouse_state,
    parse_fill,
    parse_ledger_update,
    parse_many,
    parse_mids,
)
from app.hyperliquid.rest_client import HyperliquidRestClient, HyperliquidUnavailable
from app.hyperliquid.ws_client import HyperliquidStream, wallet_subscriptions
from app.services.tracker import Tracker, now_ms

log = logging.getLogger(__name__)

WS_HEALTHY_WITHIN_S = 20.0
HISTORY_POLL_INTERVAL_S = 60.0


class LiveFeed:
    def __init__(
        self,
        tracker: Tracker,
        rest: HyperliquidRestClient,
        ws_url: str,
        reconcile_interval_s: float = 60.0,
        fallback_interval_s: float = 10.0,
    ) -> None:
        self._tracker = tracker
        self._rest = rest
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
            case "allMids":
                self._tracker.apply_mids(parse_mids(data["mids"]))
            case "clearinghouseState":
                self._tracker.apply_account(data["user"], parse_clearinghouse_state(data["clearinghouseState"]))
            case "userFills":
                self._tracker.apply_actions(data["user"], parse_many(data.get("fills", ()), parse_fill))
            case "userNonFundingLedgerUpdates":
                user = data["user"]
                updates = data.get("nonFundingLedgerUpdates", ())
                self._tracker.apply_actions(user, parse_many(updates, partial(parse_ledger_update, address=user)))
            case "error":
                log.error("Websocket error message: %s", data)

    # --- REST ---------------------------------------------------------------------------------

    async def _bootstrap(self) -> None:
        """Load positions and the last 24h of actions before the first websocket push."""
        while True:
            try:
                await self._refresh_positions()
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
                    await self._refresh_history()
            except HyperliquidUnavailable:
                log.exception("REST poll failed")
                self._tracker.set_feed_status("rest-fallback", connected=False)

    async def _refresh_positions(self) -> None:
        self._tracker.apply_mids(parse_mids(await self._rest.all_mids()))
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
