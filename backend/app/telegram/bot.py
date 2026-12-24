"""Telegram bot: command handling via long polling, and alert delivery through one rate-limited outbox.

Long polling (getUpdates) needs no public URL or webhook setup, so it works on any host.
All outgoing messages - command replies and alerts - go through a single queue so bursts are
batched into one message per chat and paced under Telegram's limits (~1 msg/s per chat).
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from html import escape

from app.domain.alerts import Alert
from app.domain.models import Wallet
from app.services.tracker import Tracker, now_ms
from app.telegram.client import TelegramApiError, TelegramClient
from app.telegram.formatting import EXPLORER_URL, alert_message, smart_money_message, status_message
from app.telegram.preferences import PreferencesStore

log = logging.getLogger(__name__)

MAX_MESSAGE_CHARS = 4000  # Telegram hard limit is 4096
BATCH_WINDOW_S = 0.5
PER_MESSAGE_GAP_S = 1.05
OUTBOX_CAPACITY = 500

Handler = Callable[["TelegramBot", int, str], str]


@dataclass(frozen=True, slots=True)
class Command:
    name: str
    usage: str
    description: str
    handler: Handler


def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def find_wallet(wallets: tuple[Wallet, ...], query: str) -> Wallet | None:
    """Match by label ("btc short", "BTC_Short"), unique label prefix ("hype"), or address prefix."""
    needle = normalize(query)
    if not needle:
        return None
    exact = [w for w in wallets if normalize(w.label) == needle]
    if exact:
        return exact[0]
    partial = [w for w in wallets if normalize(w.label).startswith(needle) or w.address.lower().startswith(query.lower())]
    return partial[0] if len(partial) == 1 else None


class TelegramBot:
    def __init__(
        self,
        client: TelegramClient,
        tracker: Tracker,
        preferences: PreferencesStore,
        allowed_chat_ids: frozenset[int],
        dashboard_url: str = "",
    ) -> None:
        self._client = client
        self._tracker = tracker
        self._prefs = preferences
        self._allowed = allowed_chat_ids
        self._dashboard_url = dashboard_url
        self._outbox: asyncio.Queue[tuple[int, str]] = asyncio.Queue(maxsize=OUTBOX_CAPACITY)
        self._told_unauthorised: set[int] = set()  # strangers get one reply, so they can't flood the outbox

    async def run(self) -> None:
        await self._client.call("deleteWebhook")  # getUpdates refuses to work while a webhook is set
        await self._client.call(
            "setMyCommands",
            commands=[{"command": c.name, "description": c.description} for c in MENU_COMMANDS],
        )
        if not self._allowed:
            log.warning("TELEGRAM_CHAT_IDS is empty: message the bot to learn your chat id")
        async with asyncio.TaskGroup() as group:
            group.create_task(self._poll_updates())
            group.create_task(self._deliver_outbox())

    # --- alerts (Tracker sink; must be sync and non-blocking) -----------------------------

    def on_alert(self, alert: Alert) -> None:
        text = alert_message(alert, latency_ms=now_ms() - alert.time_ms)
        for chat_id in self._allowed:
            prefs = self._prefs.get(chat_id)
            if prefs.alerts_enabled and alert.wallet.address not in prefs.muted:
                self._enqueue(chat_id, text)

    # --- inbound ----------------------------------------------------------------------------

    async def _poll_updates(self) -> None:
        offset: int | None = None
        while True:
            try:
                updates = await self._client.get_updates(offset)
            except TelegramApiError:
                log.exception("getUpdates failed, retrying in 5s")
                await asyncio.sleep(5)
                continue
            for update in updates:
                offset = update["update_id"] + 1
                message = update.get("message") or {}
                text, chat_id = message.get("text", ""), (message.get("chat") or {}).get("id")
                if chat_id is not None and text.startswith("/"):
                    self._handle(chat_id, text)

    def _handle(self, chat_id: int, text: str) -> None:
        if chat_id not in self._allowed:
            if chat_id in self._told_unauthorised:
                return
            self._told_unauthorised.add(chat_id)
            self._enqueue(
                chat_id,
                f"This chat is not authorised.\nYour chat id is <code>{chat_id}</code>.\n"
                f"Add it to <code>TELEGRAM_CHAT_IDS</code> and restart the service.",
            )
            return
        head, _, argument = text.partition(" ")
        name = head[1:].split("@", 1)[0].lower()
        command = COMMANDS.get(name) or COMMANDS["help"]
        try:
            self._enqueue(chat_id, command.handler(self, chat_id, argument.strip()))
        except Exception:
            log.exception("Command /%s failed", name)
            self._enqueue(chat_id, "Something went wrong handling that command. Please try again.")

    # --- outbound ---------------------------------------------------------------------------

    def _enqueue(self, chat_id: int, text: str) -> None:
        try:
            self._outbox.put_nowait((chat_id, text))
        except asyncio.QueueFull:
            log.error("Telegram outbox full, dropping message for chat %s", chat_id)

    async def _deliver_outbox(self) -> None:
        while True:
            pending = [await self._outbox.get()]
            await asyncio.sleep(BATCH_WINDOW_S)  # let a burst of alerts accumulate
            while not self._outbox.empty():
                pending.append(self._outbox.get_nowait())
            for chat_id, chunk in _batch(pending):
                try:
                    await self._client.send_message(chat_id, chunk)
                except TelegramApiError:
                    log.exception("Dropping message to chat %s", chat_id)
                await asyncio.sleep(PER_MESSAGE_GAP_S)

    # --- command handlers -------------------------------------------------------------------

    def cmd_status(self, chat_id: int, _: str) -> str:
        dashboard = self._tracker.dashboard()
        return status_message(dashboard, dashboard.wallets, "All wallets", self._dashboard_url)

    def cmd_btc(self, chat_id: int, _: str) -> str:
        dashboard = self._tracker.dashboard()
        btc = [w for w in dashboard.wallets if w.is_btc]
        return status_message(dashboard, btc, "BTC wallets", self._dashboard_url, dashboard.btc_consensus)

    def cmd_smart(self, chat_id: int, _: str) -> str:
        return smart_money_message(self._tracker.dashboard().smart_money, self._dashboard_url)

    def cmd_alerts(self, chat_id: int, argument: str) -> str:
        choice = argument.lower()
        if choice in ("on", "off"):
            self._prefs.set_alerts(chat_id, choice == "on")
        state = "ON 🔔" if self._prefs.get(chat_id).alerts_enabled else "OFF 🔕"
        return f"Alerts are <b>{state}</b> for this chat.\nUse /alerts on or /alerts off."

    def cmd_mute(self, chat_id: int, argument: str) -> str:
        return self._set_muted(chat_id, argument, muted=True)

    def cmd_unmute(self, chat_id: int, argument: str) -> str:
        return self._set_muted(chat_id, argument, muted=False)

    def cmd_wallets(self, chat_id: int, _: str) -> str:
        muted = self._prefs.get(chat_id).muted
        lines = ["<b>Tracked wallets</b>"]
        for wallet in self._tracker.wallets:
            icon = "🔕" if wallet.address in muted else "🔔"
            link = EXPLORER_URL.format(address=wallet.address)
            lines.append(f'{icon} <a href="{link}">{escape(wallet.label)}</a>{" ₿" if wallet.is_btc else ""}')
        lines.append("\nMute one with e.g. <code>/mute BTC Flip</code>")
        return "\n".join(lines)

    def cmd_help(self, chat_id: int, _: str) -> str:
        lines = ["<b>Hyperliquid whale monitor</b>", ""]
        lines += [f"{escape(c.usage)} — {escape(c.description)}" for c in COMMANDS.values() if c.name != "start"]
        lines += ["", "<i>Monitoring tool only. Not financial advice.</i>"]
        return "\n".join(lines)

    def _set_muted(self, chat_id: int, argument: str, muted: bool) -> str:
        wallet = find_wallet(self._tracker.wallets, argument)
        if wallet is None:
            names = ", ".join(w.label for w in self._tracker.wallets)
            verb = "mute" if muted else "unmute"
            return f"Which wallet? e.g. <code>/{verb} BTC Flip</code>\nOptions: {escape(names)}"
        self._prefs.set_muted(chat_id, wallet.address, muted)
        return f"{'🔕 Muted' if muted else '🔔 Unmuted'} <b>{escape(wallet.label)}</b>."


def _batch(messages: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Join queued messages per chat (order kept) into as few <=4000-char messages as possible."""
    chunks: list[tuple[int, str]] = []
    open_chunk: dict[int, int] = {}  # chat id -> index of its last chunk in `chunks`
    for chat_id, text in messages:
        index = open_chunk.get(chat_id)
        if index is not None and len(chunks[index][1]) + len(text) + 2 <= MAX_MESSAGE_CHARS:
            chunks[index] = (chat_id, f"{chunks[index][1]}\n\n{text}")
        else:
            open_chunk[chat_id] = len(chunks)
            chunks.append((chat_id, text[:MAX_MESSAGE_CHARS]))
    return chunks


COMMANDS: dict[str, Command] = {
    c.name: c
    for c in (
        Command("status", "/status", "All wallets, closest to liquidation first", TelegramBot.cmd_status),
        Command("btc", "/btc", "Only the 3 BTC wallets", TelegramBot.cmd_btc),
        Command("smart", "/smart", "Smart-money net positioning, top 5 coins", TelegramBot.cmd_smart),
        Command("alerts", "/alerts on|off", "Turn push alerts on or off (on|off)", TelegramBot.cmd_alerts),
        Command("mute", "/mute <wallet>", "Silence alerts for one wallet", TelegramBot.cmd_mute),
        Command("unmute", "/unmute <wallet>", "Resume alerts for one wallet", TelegramBot.cmd_unmute),
        Command("wallets", "/wallets", "List wallets and mute state", TelegramBot.cmd_wallets),
        Command("help", "/help", "Show help", TelegramBot.cmd_help),
        Command("start", "/start", "Show help", TelegramBot.cmd_help),
    )
}

# The command menu users see. /start still works but is Telegram's implicit entry point, so it stays out.
MENU_COMMANDS = tuple(c for c in COMMANDS.values() if c.name != "start")
