"""Core domain types. Everything past the API boundary speaks these types, never raw JSON."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Side(StrEnum):
    LONG = "Long"
    SHORT = "Short"
    FLAT = "Flat"

    @classmethod
    def of(cls, signed_size: float) -> Side:
        if signed_size > 0:
            return cls.LONG
        if signed_size < 0:
            return cls.SHORT
        return cls.FLAT


class ActionKind(StrEnum):
    OPENED = "Opened"
    ADDED = "Added"
    REDUCED = "Reduced"
    CLOSED = "Closed"
    FLIPPED = "Flipped"
    DEPOSIT = "Deposit"
    WITHDRAWAL = "Withdrawal"


class RiskLevel(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


class OrderKind(StrEnum):
    STOP_LOSS = "stop_loss"
    TAKE_PROFIT = "take_profit"
    TRAILING_STOP = "trailing_stop"
    LIMIT = "limit"


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class ExecutionStyle(StrEnum):
    TWAP = "twap"
    TAKER = "taker"
    MAKER = "maker"
    MIXED = "mixed"


class PositioningStance(StrEnum):
    """Which way the smart-money cohort leans on a coin, by notional."""

    LONG = "long"
    SHORT = "short"
    MIXED = "mixed"


class ConsensusStance(StrEnum):
    ALL_LONG = "all_long"
    ALL_SHORT = "all_short"
    SPLIT = "split"
    ALL_FLAT = "all_flat"


class DistanceTrend(StrEnum):
    SAFER = "safer"
    RISKIER = "riskier"
    FLAT = "flat"


@dataclass(frozen=True, slots=True)
class Wallet:
    label: str
    address: str
    is_btc: bool = False


@dataclass(frozen=True, slots=True)
class Position:
    coin: str
    size: float  # signed: positive = long, negative = short
    entry_price: float
    position_value: float
    unrealized_pnl: float
    liquidation_price: float | None
    leverage: float
    margin_used: float

    @property
    def side(self) -> Side:
        return Side.of(self.size)

    @property
    def implied_mark_price(self) -> float:
        return abs(self.position_value / self.size) if self.size else 0.0


@dataclass(frozen=True, slots=True)
class AccountSnapshot:
    positions: dict[str, Position]
    account_value: float
    time_ms: int


@dataclass(frozen=True, slots=True)
class Action:
    """One on-chain event: a fill turned into a position action, or a ledger transfer.

    `ref` is the exchange-issued unique id (trade id or tx hash) used for de-duplication.
    """

    kind: ActionKind
    time_ms: int
    ref: str
    usd_value: float
    coin: str | None = None
    size: float | None = None  # absolute coin quantity for trade actions
    crossed_usd: float = 0.0  # notional that crossed the spread (taker liquidity)
    twap: bool = False  # any fill belonged to a TWAP order
    fills: int = 1  # number of exchange fills merged into this action


@dataclass(frozen=True, slots=True)
class MarketContext:
    """Per-coin exchange stats from `metaAndAssetCtxs`. Mark price is deliberately not here: it ticks via websocket."""

    funding_rate: float  # hourly, as a fraction (0.0000125 = 0.00125%)
    open_interest: float  # in coins
    oracle_price: float
    day_volume_usd: float
    # The coin's base (lowest-tier) max leverage. Deliberately not the whale's position `maxLeverage`:
    # that one reflects the margin tier of a huge position, not what a normal-sized trade gets.
    max_leverage: float | None = None


@dataclass(frozen=True, slots=True)
class OpenOrder:
    coin: str
    side: OrderSide
    size: float
    kind: OrderKind
    trigger_price: float | None
    limit_price: float | None
    reduce_only: bool
    condition: str
    placed_at_ms: int


@dataclass(frozen=True, slots=True)
class TrackRecord:
    pnl_7d_usd: float | None
    pnl_30d_usd: float | None
    pnl_all_time_usd: float | None
    volume_30d_usd: float | None
    win_rate_30d_pct: float | None
    closed_trades_30d: int
    updated_at_ms: int


@dataclass(frozen=True, slots=True)
class Candle:
    close_ms: int  # last millisecond the candle covers; in the future while it is still forming
    close: float  # last trade price (not the mark price)


@dataclass(frozen=True, slots=True)
class BookLevel:
    price: float
    size: float


@dataclass(frozen=True, slots=True)
class OrderBook:
    """Top of the book, best price first on both sides."""

    coin: str
    bids: tuple[BookLevel, ...]
    asks: tuple[BookLevel, ...]
    time_ms: int
