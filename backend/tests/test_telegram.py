from app.config import WALLETS
from app.domain.alerts import Alert, AlertKind
from app.domain.models import Action, ActionKind
from app.telegram.bot import MAX_MESSAGE_CHARS, _batch, find_wallet
from app.telegram.formatting import alert_message, usd


def test_find_wallet_accepts_loose_names_and_rejects_ambiguous_prefixes():
    assert find_wallet(WALLETS, "btc short").label == "BTC Short"
    assert find_wallet(WALLETS, "BTC_Flip").label == "BTC Flip"
    assert find_wallet(WALLETS, "hype").label == "HYPE Top"
    assert find_wallet(WALLETS, "0x020ca6").label == "Maji"
    assert find_wallet(WALLETS, "btc") is None  # three matches
    assert find_wallet(WALLETS, "") is None


def test_batch_joins_per_chat_and_respects_the_size_limit():
    big = "x" * (MAX_MESSAGE_CHARS - 2)
    chunks = _batch([(1, "a"), (2, "b"), (1, "c"), (1, big)])
    assert chunks == [(1, "a\n\nc"), (2, "b"), (1, big)]


def test_usd_formatting():
    assert usd(52_453_761) == "$52.45M"
    assert usd(-1_250, signed=True) == "-$1.25K"
    assert usd(900, signed=True) == "+$900"


def test_coin_names_are_html_escaped():
    alert = Alert(AlertKind.OPENED, WALLETS[0], 0, coin="<b>X", size=1, usd_value=1e6)
    text = alert_message(alert)
    assert "&lt;b&gt;X" in text
    assert "<b>X" not in text


def test_every_alert_kind_renders():
    wallet = WALLETS[0]
    deposit = Action(ActionKind.DEPOSIT, 0, "r", 1_000_000.0)
    for kind in AlertKind:
        alert = Alert(kind, wallet, 0, coin="BTC", size=-5, previous_size=-4, usd_value=1e6,
                      liq_distance_pct=8.0, liquidation_price=95_000.0, action=deposit)
        text = alert_message(alert)
        assert "BTC Short" in text
        assert "explorer" in text
