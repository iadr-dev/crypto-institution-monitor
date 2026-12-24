"""Thin Telegram Bot API client (https://core.telegram.org/bots/api) with retry semantics.

* 429 Too Many Requests -> wait exactly `parameters.retry_after` seconds, then retry.
* 5xx / network errors  -> exponential backoff with jitter.
* other 4xx             -> not retryable (bad request, bot blocked, chat not found): raise.
"""

from __future__ import annotations

import asyncio
import logging
import random
from typing import Any

import httpx

log = logging.getLogger(__name__)

LONG_POLL_TIMEOUT_S = 50


class TelegramApiError(RuntimeError):
    def __init__(self, method: str, status: int, description: str) -> None:
        super().__init__(f"{method} failed: HTTP {status} {description}")
        self.status = status


class TelegramClient:
    def __init__(self, token: str, max_attempts: int = 5) -> None:
        # Read timeout must exceed the long-poll window or every idle getUpdates would "fail".
        self._http = httpx.AsyncClient(
            base_url=f"https://api.telegram.org/bot{token}/",
            timeout=httpx.Timeout(10.0, read=LONG_POLL_TIMEOUT_S + 15),
        )
        self._max_attempts = max_attempts

    async def aclose(self) -> None:
        await self._http.aclose()

    async def call(self, method: str, **params: Any) -> Any:
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = await self._http.post(method, json=params)
                body = response.json()
            except (httpx.TransportError, ValueError) as exc:
                delay = self._backoff(attempt)
                reason = type(exc).__name__
            else:
                if body.get("ok"):
                    return body["result"]
                status = response.status_code
                if status == 429:
                    delay = float((body.get("parameters") or {}).get("retry_after", 5))
                elif status >= 500:
                    delay = self._backoff(attempt)
                else:
                    raise TelegramApiError(method, status, body.get("description", ""))
                reason = f"HTTP {status}"
            if attempt == self._max_attempts:
                raise TelegramApiError(method, 0, f"gave up after {attempt} attempts ({reason})")
            log.warning("Telegram %s failed (%s), retry %d in %.1fs", method, reason, attempt, delay)
            await asyncio.sleep(delay)
        raise AssertionError("unreachable")

    async def get_updates(self, offset: int | None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"timeout": LONG_POLL_TIMEOUT_S, "allowed_updates": ["message"]}
        if offset is not None:
            params["offset"] = offset
        return await self.call("getUpdates", **params)

    async def send_message(self, chat_id: int, html: str) -> None:
        await self.call(
            "sendMessage",
            chat_id=chat_id,
            text=html,
            parse_mode="HTML",
            link_preview_options={"is_disabled": True},
        )

    @staticmethod
    def _backoff(attempt: int) -> float:
        return min(2**attempt, 30) + random.uniform(0, 1)
