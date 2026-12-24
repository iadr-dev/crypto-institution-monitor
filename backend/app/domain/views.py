"""Read models: the exact shapes the dashboard, mobile view and Telegram bot render."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.domain.models import AccountSnapshot, Action, Position, RiskLevel, Side, Wallet
from app.domain.risk import liquidation_distance_pct, risk_level


@dataclass(frozen=True, slots=True)
class ActionView:
    wallet_label: str
    is_btc: bool
    kind: str
    time_ms: int
    usd_value: float
    coin: str | None
    size: float | None


@dataclass(frozen=True, slots=True)
class PositionView:
    coin: str
    side: Side
    size: float  # absolute coin quantity
    notional_usd: float
    entry_price: float
    mark_price: float
    liquidation_price: float | None
    liq_distance_pct: float | None
    risk: RiskLevel
    unrealized_pnl: float
    leverage: float


@dataclass(frozen=True, slots=True)
class WalletView:
    label: str
    address: str
    is_btc: bool
    side: Side  # side of the primary (largest) position
    primary: PositionView | None
    positions: list[PositionView]
    unrealized_pnl: float  # summed over all positions
    liq_distance_pct: float | None  # closest across all positions
    risk: RiskLevel
    account_value: float
    last_action: ActionView | None
    updated_at_ms: int | None


@dataclass(frozen=True, slots=True)
class FeedStatus:
    mode: str  # "live", "rest-fallback", "demo", "connecting"
    connected: bool
    last_message_ms: int | None


@dataclass(frozen=True, slots=True)
class DashboardView:
    generated_at_ms: int
    feed: FeedStatus
    wallets: list[WalletView]
    actions: list[ActionView]


def mark_price_for(position: Position, mids: Mapping[str, float]) -> float:
    return mids.get(position.coin) or position.implied_mark_price


def build_position_view(position: Position, mids: Mapping[str, float]) -> PositionView:
    mark = mark_price_for(position, mids)
    distance = liquidation_distance_pct(position.side, mark, position.liquidation_price)
    return PositionView(
        coin=position.coin,
        side=position.side,
        size=abs(position.size),
        notional_usd=abs(position.size) * mark,
        entry_price=position.entry_price,
        mark_price=mark,
        liquidation_price=position.liquidation_price,
        liq_distance_pct=distance,
        risk=risk_level(distance),
        # Re-price PnL at the live mid so it ticks between account snapshots.
        unrealized_pnl=position.size * (mark - position.entry_price) if position.coin in mids else position.unrealized_pnl,
        leverage=position.leverage,
    )


def build_action_view(wallet: Wallet, action: Action) -> ActionView:
    return ActionView(
        wallet_label=wallet.label,
        is_btc=wallet.is_btc,
        kind=action.kind.value,
        time_ms=action.time_ms,
        usd_value=action.usd_value,
        coin=action.coin,
        size=action.size,
    )


def build_wallet_view(
    wallet: Wallet,
    account: AccountSnapshot | None,
    mids: Mapping[str, float],
    recent_actions: Sequence[Action],
) -> WalletView:
    positions = sorted(
        (build_position_view(p, mids) for p in (account.positions.values() if account else ())),
        key=lambda p: p.notional_usd,
        reverse=True,
    )
    distances = [p.liq_distance_pct for p in positions if p.liq_distance_pct is not None]
    closest = min(distances) if distances else None
    primary = positions[0] if positions else None
    return WalletView(
        label=wallet.label,
        address=wallet.address,
        is_btc=wallet.is_btc,
        side=primary.side if primary else Side.FLAT,
        primary=primary,
        positions=positions,
        unrealized_pnl=sum(p.unrealized_pnl for p in positions),
        liq_distance_pct=closest,
        risk=risk_level(closest),
        account_value=account.account_value if account else 0.0,
        last_action=build_action_view(wallet, recent_actions[0]) if recent_actions else None,
        updated_at_ms=account.time_ms if account else None,
    )


def liquidation_sort_key(view: WalletView) -> tuple[int, float, str]:
    """Closest to liquidation first; wallets without a liquidation price (flat, or fully collateralised) last."""
    if view.liq_distance_pct is None:
        return (1, 0.0, view.label)
    return (0, view.liq_distance_pct, view.label)
