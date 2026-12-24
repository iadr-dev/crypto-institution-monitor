"""Async client for Hyperliquid's public `POST /info` endpoint.

Rate limits (per IP): 1200 weight / minute. clearinghouseState and l2Book weigh 2; most other
info requests weigh 20; fill history adds weight per 20 items returned and candles per 60. The client spends
from a local token bucket sized below that limit so we never trip a 429 under normal operation.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Any

import httpx

log = logging.getLogger(__name__)

WEIGHT_LIGHT = 2
WEIGHT_STANDARD = 20
_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class HyperliquidUnavailable(RuntimeError):
    """Any REST failure: exhausted retries, rejected request, or an unparseable reply."""


class WeightBudget:
    """Token bucket: `capacity` weight, refilled continuously at `capacity` per minute."""

    def __init__(self, capacity_per_minute: float) -> None:
        self._capacity = capacity_per_minute
        self._tokens = capacity_per_minute
        self._refill_per_s = capacity_per_minute / 60.0
        self._updated = time.monotonic()
        self._lock = asyncio.Lock()

    async def spend(self, weight: float) -> None:
        async with self._lock:
            while True:
                now = time.monotonic()
                self._tokens = min(self._capacity, self._tokens + (now - self._updated) * self._refill_per_s)
                self._updated = now
                if self._tokens >= weight:
                    self._tokens -= weight
                    return
                await asyncio.sleep((weight - self._tokens) / self._refill_per_s)


class HyperliquidRestClient:
    def __init__(
        self,
        base_url: str,
        weight_budget_per_minute: float = 800,
        timeout_s: float = 10.0,
        max_attempts: int = 4,
    ) -> None:
        self._http = httpx.AsyncClient(base_url=base_url, timeout=timeout_s)
        self._budget = WeightBudget(weight_budget_per_minute)
        self._max_attempts = max_attempts

    async def aclose(self) -> None:
        await self._http.aclose()

    async def clearinghouse_state(self, user: str) -> dict[str, Any]:
        return await self._info({"type": "clearinghouseState", "user": user}, WEIGHT_LIGHT)

    async def meta_and_asset_ctxs(self) -> list[Any]:
        return await self._info({"type": "metaAndAssetCtxs"}, WEIGHT_STANDARD)

    async def frontend_open_orders(self, user: str) -> list[dict[str, Any]]:
        return await self._info({"type": "frontendOpenOrders", "user": user}, WEIGHT_STANDARD)

    async def portfolio(self, user: str) -> list[Any]:
        return await self._info({"type": "portfolio", "user": user}, WEIGHT_STANDARD)

    async def l2_book(self, coin: str) -> dict[str, Any]:
        return await self._info({"type": "l2Book", "coin": coin}, WEIGHT_LIGHT)

    async def candle_snapshot(self, coin: str, interval: str, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
        request = {"coin": coin, "interval": interval, "startTime": start_ms, "endTime": end_ms}
        candles = await self._info({"type": "candleSnapshot", "req": request}, WEIGHT_STANDARD)
        await self._budget.spend(len(candles) // 60)
        return candles

    async def user_fills_by_time(self, user: str, start_ms: int) -> list[dict[str, Any]]:
        """Fills since `start_ms`, oldest first, at most 2000, partial fills aggregated."""
        payload = {"type": "userFillsByTime", "user": user, "startTime": start_ms, "aggregateByTime": True}
        fills = await self._info(payload, WEIGHT_STANDARD)
        await self._budget.spend(len(fills) // 20)
        return fills

    async def recent_fills(self, user: str) -> list[dict[str, Any]]:
        """The user's most recent fills (at most 2000), one row per fill.

        Track-record stats use this rather than userFillsByTime: that endpoint returns the OLDEST
        2000 fills of the window, which for an active wallet would describe weeks-old trading.
        """
        fills = await self._info({"type": "userFills", "user": user}, WEIGHT_STANDARD)
        # Fill history costs an extra 1 weight per 20 items returned; pay it after the fact.
        await self._budget.spend(len(fills) // 20)
        return fills

    async def ledger_updates(self, user: str, start_ms: int) -> list[dict[str, Any]]:
        return await self._info(
            {"type": "userNonFundingLedgerUpdates", "user": user, "startTime": start_ms}, WEIGHT_STANDARD
        )

    async def _info(self, payload: dict[str, Any], weight: int) -> Any:
        await self._budget.spend(weight)
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = await self._http.post("/info", json=payload)
                if response.status_code not in _RETRYABLE_STATUS:
                    response.raise_for_status()
                    return response.json()
                reason = f"HTTP {response.status_code}"
            except httpx.TransportError as exc:  # timeouts, DNS, connection resets
                reason = type(exc).__name__
            except (httpx.HTTPStatusError, ValueError) as exc:  # 4xx or a non-JSON body: retrying won't help
                raise HyperliquidUnavailable(f"info {payload['type']} rejected: {exc}") from exc
            if attempt == self._max_attempts:
                break
            delay = min(2**attempt, 20) + random.uniform(0, 1)
            log.warning("info %s failed (%s), retry %d in %.1fs", payload["type"], reason, attempt, delay)
            await asyncio.sleep(delay)
        raise HyperliquidUnavailable(f"info {payload['type']} failed after {self._max_attempts} attempts")
