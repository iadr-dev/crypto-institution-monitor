"""Fixtures are trimmed copies of real Hyperliquid responses."""

from app.domain.models import ActionKind
from app.hyperliquid.parsing import (
    parse_clearinghouse_state,
    parse_fill,
    parse_ledger_update,
    parse_many,
    parse_mids,
)

ME = "0x218a65e21eddeece7a9df38c6bbdd89f692b7da2"

CLEARINGHOUSE = {
    "marginSummary": {"accountValue": "15521208.4994050004"},
    "assetPositions": [
        {
            "type": "oneWay",
            "position": {
                "coin": "BTC",
                "szi": "-1107.83478",
                "leverage": {"type": "isolated", "value": 8, "rawUsd": "67973974.2"},
                "entryPx": "71628.9",
                "positionValue": "52453761.1634399965",
                "unrealizedPnl": "26899327.4543030001",
                "liquidationPx": "60600.0015113499",
                "marginUsed": "15520213.0456649996",
            },
        },
        {
            "type": "oneWay",
            "position": {
                "coin": "ETH",
                "szi": "2.0",
                "leverage": {"type": "cross", "value": 10},
                "entryPx": "2208.16",
                "positionValue": "4400",
                "unrealizedPnl": "-16.3",
                "liquidationPx": None,
                "marginUsed": "440",
            },
        },
    ],
    "time": 1798014371746,
}


def test_clearinghouse_state_parses_signed_sizes_and_null_liquidation():
    snap = parse_clearinghouse_state(CLEARINGHOUSE)
    btc, eth = snap.positions["BTC"], snap.positions["ETH"]
    assert btc.size == -1107.83478
    assert btc.liquidation_price == 60600.0015113499
    assert btc.leverage == 8
    assert eth.liquidation_price is None
    assert snap.account_value == 15521208.4994050004
    assert snap.time_ms == 1798014371746


def test_mids_keep_only_perps():
    assert parse_mids({"BTC": "87000.5", "@107": "18.6", "PURR/USDC": "0.2", "#1141": "0.5"}) == {"BTC": 87000.5}


def fill(side: str, sz: str, start: str, dir_: str = "Open Long", coin: str = "BTC") -> dict:
    return {"coin": coin, "px": "100.0", "sz": sz, "side": side, "time": 1, "startPosition": start, "dir": dir_, "tid": 7}


def test_fills_classify_from_start_and_end_position():
    assert parse_fill(fill("B", "3", "0")).kind is ActionKind.OPENED
    assert parse_fill(fill("B", "3", "10")).kind is ActionKind.ADDED
    assert parse_fill(fill("A", "3", "10")).kind is ActionKind.REDUCED
    assert parse_fill(fill("A", "0.1", "0.1")).kind is ActionKind.CLOSED
    assert parse_fill(fill("A", "15", "10")).kind is ActionKind.FLIPPED
    assert parse_fill(fill("A", "3", "-10")).kind is ActionKind.ADDED  # adding to a short


def test_spot_fills_are_ignored():
    assert parse_fill(fill("B", "3", "0", dir_="Buy", coin="@107")) is None


def test_ledger_directions():
    def update(delta: dict) -> dict:
        return {"time": 5, "hash": "0x1", "delta": delta}

    deposit = parse_ledger_update(update({"type": "deposit", "usdc": "1000.0"}), ME)
    assert (deposit.kind, deposit.usd_value) == (ActionKind.DEPOSIT, 1000.0)

    withdraw = parse_ledger_update(update({"type": "withdraw", "usdc": "999.0", "fee": "1.0"}), ME)
    assert withdraw.kind is ActionKind.WITHDRAWAL

    inbound = {"type": "send", "user": "0x6b9e", "destination": ME, "usdcValue": "749999.8"}
    assert parse_ledger_update(update(inbound), ME).kind is ActionKind.DEPOSIT

    outbound = {"type": "internalTransfer", "user": ME, "destination": "0x36", "usdc": "4561.97"}
    assert parse_ledger_update(update(outbound), ME).kind is ActionKind.WITHDRAWAL

    self_move = {"type": "send", "user": ME, "destination": ME, "usdcValue": "10"}
    assert parse_ledger_update(update(self_move), ME) is None

    assert parse_ledger_update(update({"type": "accountClassTransfer", "usdc": "5", "toPerp": False}), ME) is None

    # Real shape: a move to the wallet's own HyperEVM account via the system address is not a withdrawal.
    to_evm = {"type": "send", "user": ME, "destination": "0x2000000000000000000000000000000000000000",
              "usdcValue": "1200000.0"}
    assert parse_ledger_update(update(to_evm), ME) is None
    hype_bridge = {"type": "spotTransfer", "user": ME, "destination": "0x" + "2" * 40, "usdcValue": "5"}
    assert parse_ledger_update(update(hype_bridge), ME) is None


def test_parse_many_skips_malformed_items():
    good = fill("B", "1", "0")
    assert len(parse_many([good, {"coin": "BTC"}], parse_fill)) == 1
