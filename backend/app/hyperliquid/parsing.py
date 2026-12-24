"""Boundary between Hyperliquid's JSON (strings for numbers, many shapes) and domain types.

Shapes follow the official info-endpoint and websocket docs, verified against live responses:
https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from app.domain.actions import classify_position_change
from app.domain.models import AccountSnapshot, Action, ActionKind, Position

log = logging.getLogger(__name__)

Json = Mapping[str, Any]


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _optional_float(value: Any) -> float | None:
    parsed = _float(value, default=float("nan"))
    return None if parsed != parsed else parsed  # NaN check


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


def parse_mids(raw: Json) -> dict[str, float]:
    """`allMids` contains spot pairs ("@107", "PURR/USDC") and outcome tokens ("#123"); keep perps only."""
    return {coin: _float(px) for coin, px in raw.items() if coin[:1] not in "@#" and "/" not in coin}


def _is_perp_fill(raw: Json) -> bool:
    coin = str(raw.get("coin", ""))
    return raw.get("dir") not in ("Buy", "Sell") and not coin.startswith("@") and "/" not in coin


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
    return Action(
        kind=kind,
        time_ms=int(raw["time"]),
        ref=f"fill:{raw.get('tid')}",
        usd_value=size * _float(raw.get("px")),
        coin=raw["coin"],
        size=size,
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
