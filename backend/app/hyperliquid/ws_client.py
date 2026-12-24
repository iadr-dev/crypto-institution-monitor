"""Hyperliquid websocket stream with automatic reconnect.

Per the docs the server drops a connection that has been silent for 60 s, and accepts
`{"method": "ping"}` as an application heartbeat. We send that every 30 s, and independently
treat 45 s without *any* inbound message as a dead connection and reconnect.
Limits: 10 unique users across user subscriptions, 1000 subscriptions per IP.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Sequence
from typing import Any

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

log = logging.getLogger(__name__)

HEARTBEAT_INTERVAL_S = 30.0
IDLE_TIMEOUT_S = 45.0


def wallet_subscriptions(addresses: Sequence[str]) -> list[dict[str, Any]]:
    subscriptions: list[dict[str, Any]] = [{"type": "fastAssetCtxs"}]
    for user in addresses:
        subscriptions += [
            {"type": "clearinghouseState", "user": user},
            {"type": "userFills", "user": user, "aggregateByTime": True},
            {"type": "userNonFundingLedgerUpdates", "user": user},
            {"type": "openOrders", "user": user},
        ]
    return subscriptions


class HyperliquidStream:
    def __init__(self, url: str, subscriptions: Sequence[dict[str, Any]]) -> None:
        self._url = url
        self._subscriptions = subscriptions

    async def messages(self) -> AsyncIterator[tuple[str, Any]]:
        """Yield `(channel, data)` forever, reconnecting with exponential backoff on any failure."""
        # `connect` as an async iterator reconnects with backoff on transient errors.
        async for ws in connect(self._url, ping_interval=None, max_size=2**23, open_timeout=15):
            heartbeat = asyncio.create_task(self._heartbeat(ws))
            try:
                for subscription in self._subscriptions:
                    await ws.send(json.dumps({"method": "subscribe", "subscription": subscription}))
                log.info("Websocket connected, %d subscriptions sent", len(self._subscriptions))
                while True:
                    raw = await asyncio.wait_for(ws.recv(), timeout=IDLE_TIMEOUT_S)
                    message = json.loads(raw)
                    channel = message.get("channel")
                    if channel in ("pong", "subscriptionResponse"):
                        continue
                    yield channel, message.get("data")
            except (ConnectionClosed, OSError) as exc:  # OSError includes TimeoutError
                log.warning("Websocket dropped (%s), reconnecting", type(exc).__name__)
                continue
            finally:
                heartbeat.cancel()

    @staticmethod
    async def _heartbeat(ws: ClientConnection) -> None:
        ping = json.dumps({"method": "ping"})
        while True:
            await asyncio.sleep(HEARTBEAT_INTERVAL_S)
            try:
                await ws.send(ping)
            except ConnectionClosed:
                return
