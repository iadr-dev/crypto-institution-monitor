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
