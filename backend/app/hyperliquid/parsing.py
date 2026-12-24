"""Boundary between Hyperliquid's JSON (strings for numbers, many shapes) and domain types.

Shapes follow the official info-endpoint and websocket docs, verified against live responses:
https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint
"""

from __future__ import annotations

import base64
import json
import logging
import math
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from typing import Any

from app.domain.actions import classify_position_change
from app.domain.market import order_kind
from app.domain.models import (
    AccountSnapshot,
    Action,
    ActionKind,
    BookLevel,
    Candle,
    MarketContext,
    OpenOrder,
    OrderBook,
    OrderKind,
    OrderSide,
    Position,
    TrackRecord,
)
from app.domain.smart_money import LeaderboardRow
from app.domain.track import win_rate_pct

log = logging.getLogger(__name__)

Json = Mapping[str, Any]


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _optional_float(value: Any) -> float | None:
    parsed = _float(value, default=math.nan)
    return None if math.isnan(parsed) else parsed


def parse_position(raw: Json) -> Position:
    leverage = raw.get("leverage") or {}
    return Position(
        coin=raw["coin"],
        size=_float(raw.get("szi")),
        entry_price=_float(raw.get("entryPx")),
        position_value=_float(raw.get("positionValue")),
        unrealized_pnl=_float(raw.get("unrealizedPnl")),
        liquidation_price=_optional_float(raw.get("liquidationPx")),
        leverage=_float(leverage.get("value")),
        margin_used=_float(raw.get("marginUsed")),
    )


def parse_clearinghouse_state(raw: Json) -> AccountSnapshot:
    positions = (parse_position(entry["position"]) for entry in raw.get("assetPositions", ()))
    return AccountSnapshot(
        positions={p.coin: p for p in positions if p.size != 0},
        account_value=_float((raw.get("marginSummary") or {}).get("accountValue")),
        time_ms=int(raw.get("time") or 0),
    )


def is_perp_coin(coin: str) -> bool:
    """Default-dex perps only: spot pairs ("@107", "PURR/USDC"), outcome tokens ("#123") and builder dexes ("xyz:GOLD") are out."""
    return bool(coin) and coin[0] not in "@#" and "/" not in coin and ":" not in coin


def parse_fast_asset_ctxs(data: str) -> tuple[dict[str, float], dict[str, float]]:
    """`fastAssetCtxs` pushes base64 of a raw-DEFLATE JSON `{coin: {markPx, midPx}}`. Returns `(marks, mids)`."""
    contexts = json.loads(zlib.decompress(base64.b64decode(data), wbits=-15))
    return _quotes(contexts.items())


def _quotes(rows: Iterable[tuple[str, Json]]) -> tuple[dict[str, float], dict[str, float]]:
    marks: dict[str, float] = {}
    mids: dict[str, float] = {}
    for coin, ctx in rows:
        if not is_perp_coin(coin):
            continue
        for target, key in ((marks, "markPx"), (mids, "midPx")):
            price = _float(ctx.get(key))
            if price > 0:
                target[coin] = price
    return marks, mids


def _asset_rows(raw: Sequence[Any]) -> Iterator[tuple[str, Json]]:
    """`metaAndAssetCtxs` is `[meta, ctxs]`; the universe and ctx lists are index-aligned."""
    universe, contexts = raw[0]["universe"], raw[1]
    return zip((asset["name"] for asset in universe), contexts, strict=False)


def _max_leverage_by_coin(raw: Sequence[Any]) -> dict[str, float | None]:
    return {asset["name"]: _optional_float(asset.get("maxLeverage")) for asset in raw[0]["universe"]}


def parse_meta_quotes(raw: Sequence[Any]) -> tuple[dict[str, float], dict[str, float]]:
    return _quotes(_asset_rows(raw))


def parse_market_contexts(raw: Sequence[Any]) -> dict[str, MarketContext]:
    max_leverage = _max_leverage_by_coin(raw)
    return {
        coin: MarketContext(
            funding_rate=_float(ctx.get("funding")),
            open_interest=_float(ctx.get("openInterest")),
            oracle_price=_float(ctx.get("oraclePx")),
            day_volume_usd=_float(ctx.get("dayNtlVlm")),
            max_leverage=max_leverage.get(coin),
        )
        for coin, ctx in _asset_rows(raw)
        if is_perp_coin(coin)
    }


def parse_order_book(raw: Json) -> OrderBook:
    bids, asks = (tuple(BookLevel(_float(lv["px"]), _float(lv["sz"])) for lv in side) for side in raw["levels"])
    return OrderBook(coin=raw["coin"], bids=bids, asks=asks, time_ms=int(raw.get("time") or 0))


def parse_candle(raw: Json) -> Candle:
    return Candle(close_ms=int(raw["T"]), close=_float(raw.get("c")))


def parse_candles(raw: Iterable[Json]) -> list[Candle]:
    """`candleSnapshot` rows, oldest first."""
    return sorted(parse_many(raw, parse_candle), key=lambda c: c.close_ms)


# --- open orders ------------------------------------------------------------------------------

_MARKET_TRIGGERS = frozenset({OrderKind.STOP_LOSS, OrderKind.TAKE_PROFIT})


def parse_open_order(raw: Json) -> OpenOrder | None:
    coin = str(raw["coin"])
    if not is_perp_coin(coin):
        return None
    order_type = str(raw.get("orderType", ""))
    kind = order_kind(order_type)
    trigger = _float(raw.get("triggerPx")) if raw.get("isTrigger") else 0.0
    limit = _float(raw.get("limitPx"))
    market_trigger = kind in _MARKET_TRIGGERS and order_type.endswith("Market")
    return OpenOrder(
        coin=coin,
        side=OrderSide.BUY if raw.get("side") == "B" else OrderSide.SELL,
        size=_float(raw.get("sz")),
        kind=kind,
        trigger_price=trigger if trigger > 0 else None,
        limit_price=limit if limit > 0 and not market_trigger else None,
        reduce_only=bool(raw.get("reduceOnly")),
        condition=str(raw.get("triggerCondition") or ""),
        placed_at_ms=int(raw.get("timestamp") or 0),
    )


# --- track record -----------------------------------------------------------------------------

TRACK_WINDOWS = {"week": "perpWeek", "month": "perpMonth", "all_time": "perpAllTime"}


def _portfolio_window(raw: Sequence[Any], name: str) -> tuple[float | None, float | None]:
    """`(pnl, volume)` of one `portfolio` window; pnl is the last point of its history."""
    for window, body in raw:
        if window == name:
            history = body.get("pnlHistory") or ()
            pnl = _optional_float(history[-1][1]) if history else None
            return pnl, _optional_float(body.get("vlm"))
    return None, None


def closed_order_pnls(fills: Iterable[Json]) -> list[float]:
    """Realised PnL per closing order: perp fills that do not open, summed by order id."""
    by_order: dict[Any, float] = {}
    for fill in fills:
        if not _is_perp_fill(fill) or str(fill.get("dir", "")).startswith("Open"):
            continue
        by_order[fill.get("oid")] = by_order.get(fill.get("oid"), 0.0) + _float(fill.get("closedPnl"))
    return list(by_order.values())


def parse_track_record(portfolio: Sequence[Any], fills_30d: Iterable[Json], now_ms: int) -> TrackRecord:
    week, _ = _portfolio_window(portfolio, TRACK_WINDOWS["week"])
    month, month_volume = _portfolio_window(portfolio, TRACK_WINDOWS["month"])
    all_time, _ = _portfolio_window(portfolio, TRACK_WINDOWS["all_time"])
    pnls = closed_order_pnls(fills_30d)
    return TrackRecord(
        pnl_7d_usd=week,
        pnl_30d_usd=month,
        pnl_all_time_usd=all_time,
        volume_30d_usd=month_volume,
        win_rate_30d_pct=win_rate_pct(pnls),
        closed_trades_30d=len(pnls),
        updated_at_ms=now_ms,
    )


def _is_perp_fill(raw: Json) -> bool:
    return raw.get("dir") not in ("Buy", "Sell") and is_perp_coin(str(raw.get("coin", "")))


def parse_fill(raw: Json) -> Action | None:
    """A perp fill becomes Opened/Added/Reduced/Closed/Flipped from its start and end position."""
    if not _is_perp_fill(raw):
        return None
    size = _float(raw.get("sz"))
    start = _float(raw.get("startPosition"))
    end = start + size if raw.get("side") == "B" else start - size
    end = round(end, 10)  # absorb float noise so a full close lands on exactly 0
    kind = classify_position_change(start, end)
    if kind is None:
        return None
    usd = size * _float(raw.get("px"))
    return Action(
        kind=kind,
        time_ms=int(raw["time"]),
        ref=f"fill:{raw.get('tid')}",
        usd_value=usd,
        coin=raw["coin"],
        size=size,
        crossed_usd=usd if raw.get("crossed") else 0.0,
        twap=raw.get("twapId") is not None,
    )


# --- ledger -----------------------------------------------------------------------------------
# Each rule maps a `delta` (plus the tracked address) to (kind, usd) or None to ignore the update.
# Internal moves (perp<->spot class transfers, staking, lending) are deliberately not "transfers".

LedgerRule = Callable[[Json, str], tuple[ActionKind, float] | None]


HYPE_SYSTEM_ADDRESS = "0x" + "2" * 40


def is_system_address(address: str) -> bool:
    """Bridge addresses that move funds to the same user's HyperEVM account.

    HYPE uses 0x2222...2222; other tokens use 0x20 followed by zeros and the token index.
    """
    if address == HYPE_SYSTEM_ADDRESS:
        return True
    return address.startswith("0x20") and len(address) == 42 and len(address[4:].lstrip("0")) <= 4


def _directional(amount_key: str) -> LedgerRule:
    def rule(delta: Json, address: str) -> tuple[ActionKind, float] | None:
        source = str(delta.get("user", "")).lower()
        destination = str(delta.get("destination", "")).lower()
        if source == destination or is_system_address(source) or is_system_address(destination):
            return None  # moving funds between own dexes, sub-ledgers or HyperEVM
        amount = _float(delta.get(amount_key))
        if destination == address:
            return ActionKind.DEPOSIT, amount
        if source == address:
            return ActionKind.WITHDRAWAL, amount
        return None

    return rule


LEDGER_RULES: dict[str, LedgerRule] = {
    "deposit": lambda d, _: (ActionKind.DEPOSIT, _float(d.get("usdc"))),
    "withdraw": lambda d, _: (ActionKind.WITHDRAWAL, _float(d.get("usdc"))),
    "send": _directional("usdcValue"),
    "spotTransfer": _directional("usdcValue"),
    "internalTransfer": _directional("usdc"),
    "subAccountTransfer": _directional("usdc"),
}


def parse_ledger_update(raw: Json, address: str) -> Action | None:
    delta = raw.get("delta") or {}
    rule = LEDGER_RULES.get(str(delta.get("type")))
    if rule is None:
        return None
    result = rule(delta, address.lower())
    if result is None:
        return None
    kind, usd = result
    return Action(kind=kind, time_ms=int(raw["time"]), ref=f"ledger:{raw.get('hash')}:{delta.get('type')}:{raw['time']}", usd_value=usd)


def parse_many[T](items: Iterable[Json], parse: Callable[[Json], T | None]) -> list[T]:
    """Parse a batch, skipping (and logging) malformed entries instead of dropping the whole batch."""
    parsed: list[T] = []
    for item in items:
        try:
            value = parse(item)
        except (KeyError, TypeError, ValueError):
            log.warning("Skipping malformed item: %.200s", item)
            continue
        if value is not None:
            parsed.append(value)
    return parsed


# --- stats-data downloads ----------------------------------------------------------------------
# These are tens of megabytes. An object hook shrinks each entry as soon as it is read, so the whole
# JSON tree never exists in memory at once, and (running Python per object) lets other threads run
# while the parse is in a worker thread.


def _leaderboard_row(raw: Json) -> Json | LeaderboardRow:
    if "ethAddress" not in raw:
        return raw
    windows = dict(raw.get("windowPerformances", ()))
    month, all_time = windows.get("month", {}), windows.get("allTime", {})
    return LeaderboardRow(
        address=str(raw["ethAddress"]).lower(),
        display_name=raw.get("displayName") or None,
        account_value=_float(raw.get("accountValue")),
        month_pnl=_float(month.get("pnl")),
        month_roi=_float(month.get("roi")),
        month_volume=_float(month.get("vlm")),
        all_time_pnl=_float(all_time.get("pnl")),
    )


def parse_leaderboard(payload: bytes) -> list[LeaderboardRow]:
    rows = json.loads(payload, object_hook=_leaderboard_row)["leaderboardRows"]
    if not rows:
        raise ValueError("leaderboard has no rows")
    return rows


def _vault_address(raw: Json) -> Json | str:
    """Collapses `{summary: {vaultAddress, ...}, apr, pnls}` to the address, innermost object first."""
    if "vaultAddress" in raw:
        return str(raw["vaultAddress"]).lower()
    return raw.get("summary", raw)


def parse_vault_addresses(payload: bytes) -> frozenset[str]:
    """Raises rather than return nothing: without the list, vaults would pass for traders."""
    addresses = frozenset(json.loads(payload, object_hook=_vault_address))
    if not addresses:
        raise ValueError("vault list is empty")
    return addresses
