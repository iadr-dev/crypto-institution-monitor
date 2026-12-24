"""Application entry point: wires feed -> tracker -> (API, Telegram) and serves the web dashboard and mobile PWA.

Run locally:  uvicorn app.main:app --reload      (from the backend/ folder)
"""

from __future__ import annotations

import asyncio
import mimetypes
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from os import PathLike, stat_result
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import QueryParams
from starlette.responses import Response
from starlette.types import Scope

from app.api.routes import build_router
from app.config import WALLETS, Settings
from app.domain.alerts import AlertEngine
from app.feeds.demo import DemoFeed
from app.feeds.live import LiveFeed
from app.hyperliquid.rest_client import HyperliquidRestClient
from app.hyperliquid.stats_client import HyperliquidStatsClient
from app.services.tracker import Tracker, now_ms
from app.telegram.bot import TelegramBot
from app.telegram.client import TelegramClient
from app.telegram.preferences import PreferencesStore
from app.web_assets import FrontendPages, page_response

log = logging.getLogger("app")
mimetypes.add_type("application/manifest+json", ".webmanifest")


async def supervise(name: str, run: Callable[[], Awaitable[None]]) -> None:
    """Keep a background service alive: log any crash and restart it with capped backoff."""
    delay = 1.0
    while True:
        started = asyncio.get_running_loop().time()
        try:
            await run()
            log.warning("%s exited, restarting", name)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("%s crashed, restarting in %.0fs", name, delay)
        if asyncio.get_running_loop().time() - started > 60:
            delay = 1.0  # it ran fine for a while; this is a fresh failure
        await asyncio.sleep(delay)
        delay = min(delay * 2, 60.0)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one INFO line per request is noise
    tracker = Tracker(WALLETS, AlertEngine(settings.alert_thresholds, started_ms=now_ms()))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        closers: list[Callable[[], Awaitable[None]]] = []
        services: dict[str, Callable[[], Awaitable[None]]] = {}

        if settings.demo_mode:
            services["demo-feed"] = DemoFeed(tracker).run
        else:
            rest = HyperliquidRestClient(settings.hl_api_url, settings.rest_weight_budget_per_min)
            stats = HyperliquidStatsClient(settings.hl_stats_url)
            closers += [rest.aclose, stats.aclose]
            feed = LiveFeed(
                tracker,
                rest,
                settings.hl_ws_url,
                settings.reconcile_interval_s,
                settings.fallback_poll_interval_s,
                stats=stats,
                cohort_size=settings.smart_money_cohort_size,
            )
            services["live-feed"] = feed.run

        if settings.telegram_enabled:
            client = TelegramClient(settings.telegram_bot_token.get_secret_value())
            closers.append(client.aclose)
            bot = TelegramBot(
                client,
                tracker,
                PreferencesStore(settings.data_dir / "telegram_prefs.json"),
                settings.allowed_chat_ids,
                settings.public_url,
            )
            tracker.add_alert_sink(bot.on_alert)
            services["telegram-bot"] = bot.run
        else:
            log.info("TELEGRAM_BOT_TOKEN not set: Telegram bot disabled")

        tasks = [asyncio.create_task(supervise(name, run), name=name) for name, run in services.items()]
        log.info("Started: %s", ", ".join(services))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for close in closers:
                await close()

    app = FastAPI(title="Hyperliquid Whale Monitor", lifespan=lifespan, docs_url="/api/docs", redoc_url=None)
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.include_router(build_router(tracker))
    app.state.tracker = tracker
    _mount_frontends(app, settings)
    return app


class RevalidatedStaticFiles(StaticFiles):
    """Static files the browser must re-check on every load, unless the URL names the current content.

    Without a Cache-Control header browsers cache JS/CSS heuristically, so after a deploy a visitor can
    get the new HTML with old JavaScript. `no-cache` keeps the copy but revalidates it; unchanged files
    cost a 304 with an empty body. A `?v=` equal to `version` changes with the content, so that URL can
    be kept for a year without asking again.
    """

    def __init__(self, *args: Any, version: Callable[[], str] | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._version = version  # called per request: the version follows the files on disk

    def file_response(
        self, full_path: PathLike[str], stat_result: stat_result, scope: Scope, status_code: int = 200
    ) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        requested = QueryParams(scope["query_string"]).get("v")
        current = self._version is not None and requested == self._version()
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if current else "no-cache"
        return response


def _mount_frontends(app: FastAPI, settings: Settings) -> None:
    mobile_dir, web_dir = settings.mobile_dir, settings.web_dir
    pages = FrontendPages(web_dir, mobile_dir)

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/index.html", methods=["GET", "HEAD"], include_in_schema=False)
    async def dashboard_page(request: Request) -> Response:
        return page_response(request, pages.current().web_html)

    @app.api_route("/m/", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/m/index.html", methods=["GET", "HEAD"], include_in_schema=False)
    async def app_page(request: Request) -> Response:
        return page_response(request, pages.current().mobile_html)

    @app.get("/m", include_in_schema=False)
    async def mobile_redirect() -> RedirectResponse:
        return RedirectResponse("/m/")

    # Served by a route (not the static mount) so it is never cached and its scope covers /m/.
    @app.get("/m/sw.js", include_in_schema=False)
    async def service_worker() -> FileResponse:
        return FileResponse(mobile_dir / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    app.mount("/m", RevalidatedStaticFiles(directory=mobile_dir, html=True), name="mobile")
    app.mount("/", RevalidatedStaticFiles(directory=web_dir, html=True, version=lambda: pages.current().version), name="web")


app = create_app()
