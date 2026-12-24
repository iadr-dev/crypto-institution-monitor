"""Read models: the exact shapes the dashboard, mobile view and Telegram bot render."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from app.domain.history import DistanceHistory, distance_history
from app.domain.market import (
    classify_execution,
    distance_pct,
    funding_apr_pct,
    move_since_entry_pct,
    pays_funding,
    premium_pct,
)
from app.domain.models import (
    AccountSnapshot,
    Action,
    ActionKind,
    Candle,
    ConsensusStance,
    MarketContext,
    OpenOrder,
    OrderBook,
    OrderKind,
    OrderSide,
    Position,
    RiskLevel,
    Side,
    TrackRecord,
    Wallet,
)
from app.domain.risk import liquidation_distance_pct, risk_level
from app.domain.slippage import copy_slippage
from app.domain.smart_money import (
    CohortPosition,
    CoinPositioning,
    LeaderboardRank,
    LeaderboardSelection,
    coin_positioning,
)

_TRANSFERS = frozenset({ActionKind.DEPOSIT, ActionKind.WITHDRAWAL})
SLIPPAGE_DECIMALS = 2


@dataclass(frozen=True, slots=True)
class ActionView:
    wallet_label: str
    is_btc: bool
    kind: str
    time_ms: int
    usd_value: float
    coin: str | None
    size: float | None
    execution: str | None  # ExecutionStyle value for trades, None for transfers
    fills: int


@dataclass(frozen=True, slots=True)
class MarketView:
    funding_rate_hourly_pct: float
    funding_apr_pct: float
    pays_funding: bool
    open_interest_usd: float
    oi_share_pct: float | None
    premium_pct: float | None
    day_volume_usd: float


@dataclass(frozen=True, slots=True)
class OrderView:
    kind: OrderKind
    side: OrderSide
    size: float
    trigger_price: float | None
    limit_price: float | None
    distance_pct: float | None
    reduce_only: bool
    condition: str
    placed_at_ms: int


@dataclass(frozen=True, slots=True)
class SlippageTier:
    notional_usd: int
    bps: float | None  # None: the visible book cannot fill this notional


@dataclass(frozen=True, slots=True)
class SlippageView:
    side: OrderSide  # the side you would trade to copy the position
    tiers: list[SlippageTier]
    updated_at_ms: int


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
    max_leverage: float | None
    mid_price: float | None
    move_since_entry_pct: float | None
    market: MarketView | None
    orders: list[OrderView]
    slippage: SlippageView | None
    liq_distance_history: DistanceHistory | None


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
    track_record: TrackRecord | None
    leaderboard: LeaderboardRank | None


@dataclass(frozen=True, slots=True)
class FeedStatus:
    mode: str  # "live", "rest-fallback", "demo", "connecting"
    connected: bool
    last_message_ms: int | None


@dataclass(frozen=True, slots=True)
class BtcConsensus:
    stance: ConsensusStance
    long_wallets: list[str]
    short_wallets: list[str]
    flat_wallets: list[str]
    net_btc: float  # signed: long minus short, BTC positions only
    net_usd: float


@dataclass(frozen=True, slots=True)
class CohortWalletView:
    address: str
    display_name: str | None
    rank_roi_30d: int
    roi_30d_pct: float
    pnl_30d_usd: float
    pnl_all_time_usd: float
    account_value_usd: float
    positions: list[CohortPosition]  # largest first
    updated_at_ms: int | None  # None until this wallet's positions have been read once


@dataclass(frozen=True, slots=True)
class SmartMoneyView:
    updated_at_ms: int  # when the leaderboard was fetched
    cohort_size: int
    candidates: int
    coins: list[CoinPositioning]
    wallets: list[CohortWalletView]


@dataclass(frozen=True, slots=True)
class DashboardView:
    generated_at_ms: int
    feed: FeedStatus
    wallets: list[WalletView]
    actions: list[ActionView]
    btc_consensus: BtcConsensus
    smart_money: SmartMoneyView | None


@dataclass(frozen=True, slots=True)
class ViewContext:
    """Everything the tracker knows besides accounts and action logs, as read-only lookups."""

    marks: Mapping[str, float] = field(default_factory=dict)
    mids: Mapping[str, float] = field(default_factory=dict)
    market: Mapping[str, MarketContext] = field(default_factory=dict)
    books: Mapping[str, OrderBook] = field(default_factory=dict)
    orders: Mapping[str, Sequence[OpenOrder]] = field(default_factory=dict)  # by wallet address
    tracks: Mapping[str, TrackRecord] = field(default_factory=dict)  # by wallet address
    candles: Mapping[str, Sequence[Candle]] = field(default_factory=dict)  # by coin, oldest first
    now_ms: int = 0
    ranks: Mapping[str, LeaderboardRank] = field(default_factory=dict)  # by lowercase wallet address


def mark_price_for(position: Position, ctx: ViewContext) -> float:
    """Exchange mark (what liquidation uses), else book mid, else the price implied by position value."""
    return ctx.marks.get(position.coin) or ctx.mids.get(position.coin) or position.implied_mark_price


def build_market_view(position: Position, mark: float, market: MarketContext) -> MarketView:
    hourly_pct = market.funding_rate * 100.0
    open_interest_usd = market.open_interest * mark
    notional = abs(position.size) * mark
    return MarketView(
        funding_rate_hourly_pct=hourly_pct,
        funding_apr_pct=funding_apr_pct(hourly_pct),
        pays_funding=pays_funding(position.side, market.funding_rate),
        open_interest_usd=open_interest_usd,
        oi_share_pct=notional / open_interest_usd * 100.0 if open_interest_usd > 0 else None,
        premium_pct=premium_pct(mark, market.oracle_price),
        day_volume_usd=market.day_volume_usd,
    )


def build_order_view(order: OpenOrder, mark: float) -> OrderView:
    reference = order.trigger_price if order.trigger_price is not None else order.limit_price
    return OrderView(
        kind=order.kind,
        side=order.side,
        size=order.size,
        trigger_price=order.trigger_price,
        limit_price=order.limit_price,
        distance_pct=distance_pct(reference, mark),
        reduce_only=order.reduce_only,
        condition=order.condition,
        placed_at_ms=order.placed_at_ms,
    )


def build_slippage_view(position: Position, book: OrderBook | None) -> SlippageView | None:
    walked = copy_slippage(book, position.side) if book else None
    if book is None or walked is None:
        return None
    buying, tiers = walked
    return SlippageView(
        side=OrderSide.BUY if buying else OrderSide.SELL,
        tiers=[SlippageTier(tier, None if bps is None else round(bps, SLIPPAGE_DECIMALS)) for tier, bps in tiers],
        updated_at_ms=book.time_ms,
    )


def build_position_view(position: Position, ctx: ViewContext, orders: Sequence[OpenOrder] = ()) -> PositionView:
    mark = mark_price_for(position, ctx)
    distance = liquidation_distance_pct(position.side, mark, position.liquidation_price)
    market = ctx.market.get(position.coin)
    quoted = position.coin in ctx.marks or position.coin in ctx.mids
    order_views = [build_order_view(o, mark) for o in orders if o.coin == position.coin]
    order_views.sort(key=lambda o: (o.distance_pct is None, o.distance_pct or 0.0))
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
        # Re-price PnL at the live mark so it ticks between account snapshots.
        unrealized_pnl=position.size * (mark - position.entry_price) if quoted else position.unrealized_pnl,
        leverage=position.leverage,
        max_leverage=market.max_leverage if market else None,
        mid_price=ctx.mids.get(position.coin),
        move_since_entry_pct=move_since_entry_pct(position.side, position.entry_price, mark),
        market=build_market_view(position, mark, market) if market else None,
        orders=order_views,
        slippage=build_slippage_view(position, ctx.books.get(position.coin)),
        liq_distance_history=distance_history(
            position.side, position.liquidation_price, ctx.candles.get(position.coin, ()), ctx.now_ms, distance
        ),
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
        execution=None
        if action.kind in _TRANSFERS
        else classify_execution(action.crossed_usd, action.usd_value, action.twap).value,
        fills=action.fills,
    )


def build_wallet_view(
    wallet: Wallet,
    account: AccountSnapshot | None,
    ctx: ViewContext,
    recent_actions: Sequence[Action],
) -> WalletView:
    orders = ctx.orders.get(wallet.address, ())
    positions = sorted(
        (build_position_view(p, ctx, orders) for p in (account.positions.values() if account else ())),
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
        track_record=ctx.tracks.get(wallet.address),
        leaderboard=ctx.ranks.get(wallet.address.lower()),
    )


def build_cohort_position(position: Position, ctx: ViewContext) -> CohortPosition:
    mark = mark_price_for(position, ctx)
    return CohortPosition(
        coin=position.coin,
        side=position.side,
        notional_usd=abs(position.size) * mark,
        liq_distance_pct=liquidation_distance_pct(position.side, mark, position.liquidation_price),
    )


def build_smart_money_view(
    selection: LeaderboardSelection, accounts: Mapping[str, AccountSnapshot], ctx: ViewContext
) -> SmartMoneyView:
    """`accounts`: the latest positions of each cohort wallet read so far, by address."""
    wallets = []
    for trader in selection.cohort:
        account = accounts.get(trader.address)
        positions = [build_cohort_position(p, ctx) for p in (account.positions.values() if account else ())]
        positions.sort(key=lambda p: p.notional_usd, reverse=True)
        wallets.append(
            CohortWalletView(
                address=trader.address,
                display_name=trader.display_name,
                rank_roi_30d=trader.rank_roi_30d,
                roi_30d_pct=trader.roi_30d_pct,
                pnl_30d_usd=trader.pnl_30d_usd,
                pnl_all_time_usd=trader.pnl_all_time_usd,
                account_value_usd=trader.account_value_usd,
                positions=positions,
                updated_at_ms=account.time_ms if account else None,
            )
        )
    return SmartMoneyView(
        updated_at_ms=selection.updated_at_ms,
        cohort_size=len(wallets),
        candidates=selection.candidates,
        coins=coin_positioning(p for wallet in wallets for p in wallet.positions),
        wallets=wallets,
    )


def liquidation_sort_key(view: WalletView) -> tuple[int, float, str]:
    """Closest to liquidation first; wallets without a liquidation price (flat, or fully collateralised) last."""
    if view.liq_distance_pct is None:
        return (1, 0.0, view.label)
    return (0, view.liq_distance_pct, view.label)
