"""Fixtures are trimmed copies of real Hyperliquid responses."""

import base64
import json
import zlib

from app.domain.models import ActionKind, OrderKind, OrderSide
from app.hyperliquid.parsing import (
    parse_clearinghouse_state,
    parse_fill,
    parse_ledger_update,
    parse_many,
    closed_order_pnls,
    parse_fast_asset_ctxs,
    parse_market_contexts,
    parse_open_order,
    parse_order_book,
    parse_track_record,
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


def encode_ctxs(contexts: dict) -> str:
    """What fastAssetCtxs pushes: base64 of raw-DEFLATE JSON."""
    compressor = zlib.compressobj(wbits=-15)
    return base64.b64encode(compressor.compress(json.dumps(contexts).encode()) + compressor.flush()).decode()


def test_fast_asset_ctxs_decode_marks_and_mids_for_perps_only():
    data = encode_ctxs(
        {
            "BTC": {"markPx": "47181.8", "midPx": "47181.5"},
            "ETH": {"markPx": "2200.5", "midPx": None},
            "@107": {"markPx": "18.6", "midPx": "18.5"},
            "PURR/USDC": {"markPx": "0.2", "midPx": "0.2"},
            "#768891": {"markPx": "0.203", "midPx": "0.178"},
            "io:EWY": {"markPx": "126.38", "midPx": "126.4"},
        }
    )
    marks, mids = parse_fast_asset_ctxs(data)
    assert marks == {"BTC": 47181.8, "ETH": 2200.5}
    assert mids == {"BTC": 47181.5}


META_AND_CTXS = [
    {"universe": [{"name": "BTC", "maxLeverage": 40}, {"name": "ETH"}]},
    [
        {"funding": "0.0000125", "openInterest": "48721.9", "dayNtlVlm": "1817835287.7", "oraclePx": "47198.7"},
        {"funding": "-0.00002", "openInterest": "1000", "dayNtlVlm": "5", "oraclePx": "2200"},
    ],
]


def test_market_contexts_pair_universe_with_ctxs():
    contexts = parse_market_contexts(META_AND_CTXS)
    assert contexts["BTC"].funding_rate == 0.0000125
    assert contexts["BTC"].open_interest == 48721.9
    assert contexts["ETH"].funding_rate == -0.00002
    # Base max leverage comes from the coin universe; unknown stays None rather than a guess.
    assert contexts["BTC"].max_leverage == 40
    assert contexts["ETH"].max_leverage is None


def order(**overrides) -> dict:
    raw = {"coin": "BTC", "side": "B", "limitPx": "41854.0", "sz": "1107.0", "timestamp": 1797976465912,
           "triggerCondition": "Activation below 37860, retracement 0.5%, best waiting", "isTrigger": True,
           "triggerPx": "0.0", "reduceOnly": True, "orderType": "Trailing Stop Market"}
    return raw | overrides


def test_order_kinds_map_from_exchange_order_type():
    kinds = {
        t: parse_open_order(order(orderType=t)).kind
        for t in ("Stop Market", "Stop Limit", "Take Profit Market", "Take Profit Limit", "Trailing Stop Market", "Limit")
    }
    assert kinds == {
        "Stop Market": OrderKind.STOP_LOSS,
        "Stop Limit": OrderKind.STOP_LOSS,
        "Take Profit Market": OrderKind.TAKE_PROFIT,
        "Take Profit Limit": OrderKind.TAKE_PROFIT,
        "Trailing Stop Market": OrderKind.TRAILING_STOP,
        "Limit": OrderKind.LIMIT,
    }


def test_trailing_stop_has_no_trigger_price_but_keeps_its_limit():
    trailing = parse_open_order(order())
    assert (trailing.side, trailing.size, trailing.reduce_only) == (OrderSide.BUY, 1107.0, True)
    assert trailing.trigger_price is None
    assert trailing.limit_price == 41854.0
    assert trailing.condition.startswith("Activation below 37860")


def test_stop_market_keeps_trigger_and_drops_the_meaningless_limit():
    stop = parse_open_order(order(orderType="Stop Market", triggerPx="52000.0", limitPx="57200.0", side="A"))
    assert (stop.trigger_price, stop.limit_price, stop.side) == (52000.0, None, OrderSide.SELL)


def test_plain_limit_order_and_spot_orders():
    limit = parse_open_order(order(orderType="Limit", isTrigger=False, triggerPx="0.0", reduceOnly=False))
    assert (limit.kind, limit.trigger_price, limit.limit_price) == (OrderKind.LIMIT, None, 41854.0)
    assert parse_open_order(order(coin="@107")) is None


def test_order_book_parses_both_sides_best_first():
    book = parse_order_book({"coin": "BTC", "time": 9, "levels": [[{"px": "99", "sz": "2", "n": 1}], [{"px": "101", "sz": "3", "n": 2}]]})
    assert (book.bids[0].price, book.asks[0].size, book.time_ms) == (99.0, 3.0, 9)


def closing_fill(oid: int, pnl: str, dir_: str = "Close Short", tid: int = 1) -> dict:
    return fill("B", "1", "-5", dir_=dir_) | {"oid": oid, "closedPnl": pnl, "tid": tid}


def test_win_rate_groups_fills_by_order_and_ignores_opens():
    fills = [
        closing_fill(1, "100", tid=1),
        closing_fill(1, "-30", tid=2),  # same order: 70 net, one win
        closing_fill(2, "-5", tid=3),
        closing_fill(3, "0", dir_="Open Short", tid=4),  # opening: not a closed trade
        closing_fill(4, "12", dir_="Long > Short", tid=5),  # flip realises PnL
        closing_fill(5, "9", dir_="Buy", tid=6) | {"coin": "@107"},  # spot
    ]
    assert sorted(closed_order_pnls(fills)) == [-5.0, 12.0, 70.0]
    portfolio = [
        ["perpWeek", {"pnlHistory": [[1, "0"], [2, "-876940.5"]], "vlm": "0.0"}],
        ["perpMonth", {"pnlHistory": [[1, "0"], [2, "12963425.19"]], "vlm": "16262600.77"}],
        ["perpAllTime", {"pnlHistory": [], "vlm": "1"}],
    ]
    record = parse_track_record(portfolio, fills, now_ms=77)
    assert (record.pnl_7d_usd, record.pnl_30d_usd, record.volume_30d_usd) == (-876940.5, 12963425.19, 16262600.77)
    assert record.pnl_all_time_usd is None
    assert record.closed_trades_30d == 3
    assert round(record.win_rate_30d_pct, 1) == 66.7


def test_win_rate_is_null_without_closed_orders():
    record = parse_track_record([], [fill("B", "1", "0")], now_ms=1)
    assert (record.win_rate_30d_pct, record.closed_trades_30d) == (None, 0)


def test_fill_execution_fields_survive_parsing():
    taker = parse_fill(fill("B", "2", "0") | {"crossed": True, "twapId": None})
    twap = parse_fill(fill("B", "2", "0") | {"crossed": False, "twapId": 123})
    assert (taker.crossed_usd, taker.twap, taker.fills) == (200.0, False, 1)
    assert (twap.crossed_usd, twap.twap) == (0.0, True)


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
