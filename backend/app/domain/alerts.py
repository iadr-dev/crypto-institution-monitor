"""Alert rules. Pure logic: no I/O, no clocks; callers pass `now_ms`.

Position alerts compare each snapshot to a per-position *baseline* size that only moves when an
alert fires. That way an order filled in many small pieces still trips the size-change rule once
the cumulative change crosses the threshold, and every alert describes the change since the last one.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

from app.domain.models import AccountSnapshot, Action, ActionKind, Position, Wallet
from app.domain.views import ActionView, PositionView


class AlertKind(StrEnum):
    OPENED = "opened"
    CLOSED = "closed"
    FLIPPED = "flipped"
    INCREASED = "increased"
    DECREASED = "decreased"
    LIQUIDATION_RISK = "liquidation_risk"
    TRANSFER = "transfer"


# Alerts that describe a trade a reader might copy; the tracker enriches these with market context.
POSITION_ALERTS = frozenset({AlertKind.OPENED, AlertKind.INCREASED, AlertKind.DECREASED, AlertKind.FLIPPED})


@dataclass(frozen=True, slots=True)
class AlertThresholds:
    size_change_pct: float = 10.0
    liq_distance_pct: float = 10.0
    liq_rearm_pct: float = 15.0  # distance must recover above this before the liq alert can fire again
    transfer_usd: float = 250_000.0
    min_notional_usd: float = 10_000.0


@dataclass(frozen=True, slots=True)
class Alert:
    kind: AlertKind
    wallet: Wallet
    time_ms: int
    coin: str | None = None
    size: float = 0.0  # signed size now (positions) or 0 (transfers)
    previous_size: float = 0.0
    usd_value: float = 0.0  # position notional, or transfer amount
    liq_distance_pct: float | None = None
    liquidation_price: float | None = None
    action: Action | None = None
    position: PositionView | None = None  # live view of the position after the change (set by the tracker)
    trade: ActionView | None = None  # the merged fills behind the change, when they have arrived


class AlertEngine:
    def __init__(self, thresholds: AlertThresholds, started_ms: int) -> None:
        self._thresholds = thresholds
        self._started_ms = started_ms
        self._baselines: dict[str, dict[str, float]] = {}
        self._liq_armed: dict[tuple[str, str], bool] = {}

    def on_account(
        self, wallet: Wallet, snapshot: AccountSnapshot, mark_prices: Mapping[str, float]
    ) -> list[Alert]:
        baseline = self._baselines.get(wallet.address)
        if baseline is None:  # first sighting: learn silently, never alert on startup state
            self._baselines[wallet.address] = {c: p.size for c, p in snapshot.positions.items()}
            return []

        alerts = (
            self._position_change(wallet, coin, baseline, snapshot, mark_prices)
            for coin in baseline.keys() | snapshot.positions.keys()
        )
        return [alert for alert in alerts if alert is not None]

    def _position_change(
        self,
        wallet: Wallet,
        coin: str,
        baseline: dict[str, float],
        snapshot: AccountSnapshot,
        mark_prices: Mapping[str, float],
    ) -> Alert | None:
        """Compare one coin to its baseline; move the baseline and return an alert if the change counts."""
        position = snapshot.positions.get(coin)
        before = baseline.get(coin, 0.0)
        after = position.size if position else 0.0
        kind = self._position_alert_kind(before, after)
        if kind is None:
            return None
        if after == 0:
            baseline.pop(coin, None)
            self._liq_armed.pop((wallet.address, coin), None)
        else:
            baseline[coin] = after
        price = mark_prices.get(coin) or (position.implied_mark_price if position else 0.0)
        if not self._is_material(before, after, price):
            return None
        return Alert(
            kind=kind,
            wallet=wallet,
            time_ms=snapshot.time_ms,
            coin=coin,
            size=after,
            previous_size=before,
            usd_value=abs(position.position_value) if position else 0.0,
            liquidation_price=position.liquidation_price if position else None,
        )

    def on_liquidation_distance(
        self, wallet: Wallet, position: Position, distance_pct: float | None, now_ms: int
    ) -> Alert | None:
        if distance_pct is None:
            return None
        key = (wallet.address, position.coin)
        if key not in self._liq_armed:  # first sighting (startup, or a new position): learn, don't page
            self._liq_armed[key] = distance_pct >= self._thresholds.liq_distance_pct
            return None
        armed = self._liq_armed[key]
        if armed and distance_pct < self._thresholds.liq_distance_pct:
            self._liq_armed[key] = False
            return Alert(
                kind=AlertKind.LIQUIDATION_RISK,
                wallet=wallet,
                time_ms=now_ms,
                coin=position.coin,
                size=position.size,
                usd_value=abs(position.position_value),
                liq_distance_pct=distance_pct,
                liquidation_price=position.liquidation_price,
            )
        if not armed and distance_pct > self._thresholds.liq_rearm_pct:
            self._liq_armed[key] = True
        return None

    def on_new_actions(self, wallet: Wallet, actions: Iterable[Action]) -> list[Alert]:
        """Large deposits/withdrawals. Backfilled history from before startup never alerts."""
        return [
            Alert(kind=AlertKind.TRANSFER, wallet=wallet, time_ms=a.time_ms, usd_value=a.usd_value, action=a)
            for a in actions
            if a.kind in (ActionKind.DEPOSIT, ActionKind.WITHDRAWAL)
            and a.usd_value >= self._thresholds.transfer_usd
            and a.time_ms >= self._started_ms
        ]

    def _position_alert_kind(self, before: float, after: float) -> AlertKind | None:
        if before == after:
            return None
        if before == 0:
            return AlertKind.OPENED
        if after == 0:
            return AlertKind.CLOSED
        if (before > 0) != (after > 0):
            return AlertKind.FLIPPED
        change_pct = abs(after - before) / abs(before) * 100.0
        if change_pct < self._thresholds.size_change_pct:
            return None
        return AlertKind.INCREASED if abs(after) > abs(before) else AlertKind.DECREASED

    def _is_material(self, before: float, after: float, price: float) -> bool:
        """Skip dust. With no known price we cannot judge size, so we err on the side of alerting."""
        if price <= 0:
            return True
        return max(abs(before), abs(after)) * price >= self._thresholds.min_notional_usd
