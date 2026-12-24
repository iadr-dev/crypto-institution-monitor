"""Client for Hyperliquid's static statistics downloads (leaderboard and vault list).

A separate host from the info API, so these do not count against its weight budget. The files are
large (about 40 MB and 14 MB, served uncompressed), hence the long timeout.
"""

from __future__ import annotations

import asyncio
import logging

import httpx

from app.hyperliquid.rest_client import HyperliquidUnavailable

log = logging.getLogger(__name__)


class HyperliquidStatsClient:
    def __init__(self, base_url: str, timeout_s: float = 120.0, max_attempts: int = 3) -> None:
        self._http = httpx.AsyncClient(base_url=base_url, timeout=timeout_s)
        self._max_attempts = max_attempts

    async def aclose(self) -> None:
        await self._http.aclose()

    async def leaderboard(self) -> bytes:
        return await self._get("/Mainnet/leaderboard")

    async def vaults(self) -> bytes:
        return await self._get("/Mainnet/vaults")

    async def _get(self, path: str) -> bytes:
        """The body as bytes: parsing it is the caller's job, off the event loop."""
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = await self._http.get(path)
                response.raise_for_status()
                return response.content
            except httpx.HTTPError as exc:
                log.warning("GET %s failed (attempt %d): %s", path, attempt, type(exc).__name__)
                if attempt < self._max_attempts:
                    await asyncio.sleep(5 * attempt)
        raise HyperliquidUnavailable(f"GET {path} failed after {self._max_attempts} attempts")
