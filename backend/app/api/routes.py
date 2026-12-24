"""HTTP surface: JSON snapshot, a server-sent-events stream, and health."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterable

from fastapi import APIRouter, Request, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.services.tracker import Tracker, now_ms

STREAM_MIN_INTERVAL_S = 1.0  # at most one push per second per client
STREAM_KEEPALIVE_S = 15.0  # comment frames keep proxies from closing idle streams
STALE_AFTER_MS = 120_000


def build_router(tracker: Tracker) -> APIRouter:
    router = APIRouter(prefix="/api")

    @router.get("/health")
    async def health(response: Response) -> dict[str, object]:
        feed = tracker.feed
        age = None if feed.last_message_ms is None else now_ms() - feed.last_message_ms
        healthy = feed.connected and age is not None and age < STALE_AFTER_MS
        # Always 200 so platform health checks don't restart us during an upstream outage;
        # the body says whether data is fresh.
        response.headers["Cache-Control"] = "no-store"
        return {"status": "ok" if healthy else "degraded", "feed": feed.mode, "last_message_age_ms": age}

    @router.get("/dashboard")
    async def dashboard() -> Response:
        return Response(
            tracker.dashboard_json(), media_type="application/json", headers={"Cache-Control": "no-store"}
        )

    @router.get("/stream", response_class=EventSourceResponse)
    async def stream(request: Request) -> AsyncIterable[ServerSentEvent]:
        yield ServerSentEvent(raw_data=tracker.dashboard_json(), event="dashboard", retry=3000)
        version = tracker.version
        while not await request.is_disconnected():
            try:
                version = await asyncio.wait_for(tracker.wait_for_change(version), STREAM_KEEPALIVE_S)
            except TimeoutError:
                yield ServerSentEvent(comment="keepalive")
                continue
            yield ServerSentEvent(raw_data=tracker.dashboard_json(), event="dashboard")
            # Coalesce bursts: changes during this pause make the next wait return at once.
            await asyncio.sleep(STREAM_MIN_INTERVAL_S)

    return router
