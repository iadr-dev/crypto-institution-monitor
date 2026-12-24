"""Bot routing with a fake Telegram client: who gets alerts, and how commands answer."""

import pytest

from app.config import WALLETS
from app.domain.alerts import Alert, AlertEngine, AlertKind, AlertThresholds
from app.services.tracker import Tracker
from app.telegram.bot import TelegramBot
from app.telegram.preferences import PreferencesStore

ALLOWED = 111


class FakeClient:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []

    async def send_message(self, chat_id: int, html: str) -> None:
        self.sent.append((chat_id, html))


@pytest.fixture
def bot(tmp_path):
    tracker = Tracker(WALLETS, AlertEngine(AlertThresholds(), started_ms=0))
    return TelegramBot(FakeClient(), tracker, PreferencesStore(tmp_path / "prefs.json"), frozenset({ALLOWED}))


def queued(bot: TelegramBot) -> list[tuple[int, str]]:
    items = []
    while not bot._outbox.empty():
        items.append(bot._outbox.get_nowait())
    return items


def alert_for(label: str) -> Alert:
    wallet = next(w for w in WALLETS if w.label == label)
    return Alert(AlertKind.OPENED, wallet, 0, coin="BTC", size=5, usd_value=500_000)


def test_alerts_respect_mute_and_off_switch(bot):
    bot._handle(ALLOWED, "/mute btc flip")
    queued(bot)
    bot.on_alert(alert_for("BTC Flip"))
    assert queued(bot) == []
    bot.on_alert(alert_for("BTC Short"))
    assert len(queued(bot)) == 1
    bot._handle(ALLOWED, "/alerts@WhaleBot off")
    queued(bot)
    bot.on_alert(alert_for("BTC Short"))
    assert queued(bot) == []


def test_unknown_chats_get_their_id_once_and_no_data(bot):
    for _ in range(50):  # a stranger spamming the bot must not fill the alert outbox
        bot._handle(999, "/status")
    [(chat_id, text)] = queued(bot)
    assert chat_id == 999
    assert "<code>999</code>" in text
    assert "Short" not in text


def test_status_and_btc_commands_render(bot):
    bot._handle(ALLOWED, "/status")
    bot._handle(ALLOWED, "/btc")
    status, btc = (text for _, text in queued(bot))
    assert "Maji" in status
    assert "Maji" not in btc
    assert "BTC Bottom" in btc


def test_preferences_survive_restart(tmp_path):
    PreferencesStore(tmp_path / "p.json").set_muted(1, "0xabc", True)
    assert PreferencesStore(tmp_path / "p.json").get(1).muted == {"0xabc"}


def test_menu_matches_the_botfather_command_list():
    """setMyCommands at startup must not overwrite the list configured in BotFather with something different."""
    from app.telegram.bot import MENU_COMMANDS

    assert [(c.name, c.description) for c in MENU_COMMANDS] == [
        ("status", "All wallets, closest to liquidation first"),
        ("btc", "Only the 3 BTC wallets"),
        ("smart", "Smart-money net positioning, top 5 coins"),
        ("alerts", "Turn push alerts on or off (on|off)"),
        ("mute", "Silence alerts for one wallet"),
        ("unmute", "Resume alerts for one wallet"),
        ("wallets", "List wallets and mute state"),
        ("help", "Show help"),
    ]
