"""Telegram message rendering (HTML parse mode). Pure functions: data in, string out."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from html import escape

from app.domain.alerts import POSITION_ALERTS, Alert, AlertKind
from app.domain.models import (
    ActionKind,
    ConsensusStance,
    ExecutionStyle,
    OrderKind,
    PositioningStance,
    RiskLevel,
    Side,
)
from app.domain.smart_money import CoinPositioning
from app.domain.views import (
    ActionView,
    BtcConsensus,
    DashboardView,
    OrderView,
    PositionView,
    SmartMoneyView,
    WalletView,
)

RISK_ICON = {
    RiskLevel.CRITICAL: "🔴",
    RiskLevel.HIGH: "🟠",
    RiskLevel.MEDIUM: "🟡",
    RiskLevel.LOW: "🟢",
    RiskLevel.NONE: "⚪",
}
BTC_TAG = " ₿"
EXPLORER_URL = "https://app.hyperliquid.xyz/explorer/address/{address}"


# --- numbers ----------------------------------------------------------------------------------


def usd(value: float, signed: bool = False) -> str:
    if value < 0:
        sign = "-"
    elif value > 0 and signed:
        sign = "+"
    else:
        sign = ""
    magnitude = abs(value)
    for threshold, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if magnitude >= threshold:
            return f"{sign}${magnitude / threshold:.2f}{suffix}"
    return f"{sign}${magnitude:,.0f}"


def price(value: float | None) -> str:
    if value is None:
        return "—"
    return f"${value:,.2f}" if value >= 100 else f"${value:,.4f}"


def quantity(value: float, coin: str) -> str:
    coin = escape(coin)
    magnitude = abs(value)
    if magnitude >= 1e6:
        return f"{magnitude / 1e6:.2f}M {coin}"
    return f"{magnitude:,.2f} {coin}" if magnitude >= 1 else f"{magnitude:.4f} {coin}"


def ago(time_ms: int, now_ms: int) -> str:
    minutes = max(0, (now_ms - time_ms) // 60_000)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes}m ago"
    return f"{minutes // 60}h {minutes % 60}m ago"


def utc_clock(time_ms: int) -> str:
    return datetime.fromtimestamp(time_ms / 1000, UTC).strftime("%H:%M:%S UTC")


# --- status -----------------------------------------------------------------------------------


def wallet_block(view: WalletView, now_ms: int) -> str:
    name = f"<b>{escape(view.label)}</b>{BTC_TAG if view.is_btc else ''}"
    lines = [f"{RISK_ICON[view.risk]} {name}"]
    primary = view.primary
    if primary is None:
        lines.append("Flat · no open positions")
    else:
        lines.append(f"{primary.side.value} {quantity(primary.size, primary.coin)} · {usd(primary.notional_usd)}")
        distance = f"{primary.liq_distance_pct:.1f}% away" if primary.liq_distance_pct is not None else "n/a"
        lines.append(f"uPnL {usd(view.unrealized_pnl, signed=True)} · Liq {distance} ({price(primary.liquidation_price)})")
        others = view.positions[1:]
        if others:
            summary = ", ".join(f"{p.coin} {p.side.value} {usd(p.notional_usd)}" for p in others[:3])
            lines.append(f"Also: {escape(summary)}")
    lines.append(f"Last: {action_phrase(view.last_action, now_ms) if view.last_action else 'no activity in 24h'}")
    return "\n".join(lines)


def action_phrase(action: ActionView, now_ms: int) -> str:
    if action.kind in (ActionKind.DEPOSIT, ActionKind.WITHDRAWAL):
        what = f"{action.kind} {usd(action.usd_value)}"
    else:
        what = f"{action.kind} {action.coin} {usd(action.usd_value)}"  # escaped below
    return f"{escape(what)} · {ago(action.time_ms, now_ms)}"


STANCE_TEXT = {
    ConsensusStance.ALL_LONG: "ALL LONG",
    ConsensusStance.ALL_SHORT: "ALL SHORT",
    ConsensusStance.SPLIT: "SPLIT",
    ConsensusStance.ALL_FLAT: "ALL FLAT",
}


def consensus_line(consensus: BtcConsensus) -> str:
    parts = [f"Consensus: <b>{STANCE_TEXT[consensus.stance]}</b>"]
    groups = (("long", consensus.long_wallets), ("short", consensus.short_wallets), ("flat", consensus.flat_wallets))
    parts += [f"{word} {escape(', '.join(labels))}" for word, labels in groups if labels]
    parts.append(f"net {consensus.net_btc:+,.0f} BTC")
    return " · ".join(parts)


def status_message(
    dashboard: DashboardView,
    wallets: Iterable[WalletView],
    title: str,
    dashboard_url: str,
    consensus: BtcConsensus | None = None,
) -> str:
    now = dashboard.generated_at_ms
    blocks = [wallet_block(view, now) for view in wallets]
    feed = dashboard.feed
    footer = f"<i>{utc_clock(now)} · feed: {escape(feed.mode)}{'' if feed.connected else ' (degraded)'}</i>"
    heading = f"<b>{escape(title)}</b> <i>(closest to liquidation first)</i>"
    parts = [heading, *([consensus_line(consensus)] if consensus else []), *blocks, footer]
    if dashboard_url:
        parts.append(f'<a href="{escape(dashboard_url)}">Open dashboard</a>')
    return "\n\n".join(parts)


# --- smart money ------------------------------------------------------------------------------

SMART_TOP_COINS = 5
POSITIONING_ICON = {PositioningStance.LONG: "🟢", PositioningStance.SHORT: "🔴", PositioningStance.MIXED: "🟡"}


def _positioning_block(row: CoinPositioning) -> str:
    return (
        f"{POSITIONING_ICON[row.stance]} <b>{escape(row.coin)}</b> {row.stance.value.upper()} "
        f"· {row.long_share_pct:.0f}% long\n"
        f"{row.long_count} long {usd(row.long_usd)} · {row.short_count} short {usd(row.short_usd)} "
        f"· net {usd(row.net_usd, signed=True)}"
    )


def smart_money_message(smart: SmartMoneyView | None, dashboard_url: str = "") -> str:
    if smart is None:
        return "Smart-money data is still loading. Try again in a minute."
    loaded = sum(wallet.updated_at_ms is not None for wallet in smart.wallets)
    parts = [f"<b>Smart money</b> <i>({smart.cohort_size} traders, top {SMART_TOP_COINS} coins by size)</i>"]
    parts += [_positioning_block(row) for row in smart.coins[:SMART_TOP_COINS]]
    if loaded < smart.cohort_size:
        parts.append(f"<i>Positions loaded for {loaded} of {smart.cohort_size} traders so far.</i>")
    elif not smart.coins:
        parts.append("No coin is held by 3 or more of them right now.")
    parts.append(f"<i>Cohort picked {utc_clock(smart.updated_at_ms)} from {smart.candidates} candidates</i>")
    if dashboard_url:
        parts.append(f'<a href="{escape(dashboard_url)}">Open dashboard</a>')
    return "\n\n".join(parts)


# --- alerts -----------------------------------------------------------------------------------


def _side_word(size: float) -> str:
    return Side.of(size).value.upper()


AlertRenderer = Callable[[Alert], str]

_ALERT_RENDERERS: dict[AlertKind, AlertRenderer] = {
    AlertKind.OPENED: lambda a: (
        f"🆕 opened <b>{_side_word(a.size)} {quantity(a.size, a.coin or '')}</b> ({usd(a.usd_value)})\n"
        f"Liq price {price(a.liquidation_price)}"
    ),
    AlertKind.INCREASED: lambda a: (
        f"📈 increased {escape(a.coin or '')} {_side_word(a.size).lower()} "
        f"{quantity(a.previous_size, '')}→ <b>{quantity(a.size, a.coin or '')}</b> "
        f"(+{(abs(a.size) / abs(a.previous_size) - 1) * 100:.0f}%) · {usd(a.usd_value)}"
    ),
    AlertKind.DECREASED: lambda a: (
        f"📉 reduced {escape(a.coin or '')} {_side_word(a.size).lower()} "
        f"{quantity(a.previous_size, '')}→ <b>{quantity(a.size, a.coin or '')}</b> "
        f"(-{(1 - abs(a.size) / abs(a.previous_size)) * 100:.0f}%) · {usd(a.usd_value)}"
    ),
    AlertKind.CLOSED: lambda a: (
        f"✅ closed {escape(a.coin or '')} {_side_word(a.previous_size).lower()} (was {quantity(a.previous_size, a.coin or '')})"
    ),
    AlertKind.FLIPPED: lambda a: (
        f"🔄 flipped {escape(a.coin or '')} {_side_word(a.previous_size)} → <b>{_side_word(a.size)}</b>\n"
        f"Now {quantity(a.size, a.coin or '')} ({usd(a.usd_value)})"
    ),
    AlertKind.LIQUIDATION_RISK: lambda a: (
        f"🚨 {escape(a.coin or '')} {_side_word(a.size).lower()} is <b>{a.liq_distance_pct or 0:.1f}% from liquidation</b>\n"
        f"Liq price {price(a.liquidation_price)} · size {usd(a.usd_value)}"
    ),
    AlertKind.TRANSFER: lambda a: (
        f"{'💰' if a.action and a.action.kind == ActionKind.DEPOSIT else '🏧'} "
        f"large {(a.action.kind.value if a.action else 'transfer').lower()}: <b>{usd(a.usd_value)}</b>"
    ),
}


# --- position-alert context -------------------------------------------------------------------

EXECUTION_TEXT = {
    ExecutionStyle.TAKER: "aggressive taker",
    ExecutionStyle.MAKER: "passive maker",
    ExecutionStyle.TWAP: "TWAP",
    ExecutionStyle.MIXED: "mixed taker/maker",
}
EXIT_LABEL = {
    OrderKind.STOP_LOSS: "stop loss",
    OrderKind.TAKE_PROFIT: "take profit",
    OrderKind.TRAILING_STOP: "trailing stop",
}
COPY_TIER_USD = 100_000
MAX_EXIT_LINES = 2
_BIG_NUMBER = re.compile(r"\d{4,}(?:\.\d+)?")


def _level(value: float) -> str:
    return f"${value:,.0f}" if value >= 1000 else price(value)


def _thousands(text: str) -> str:
    return _BIG_NUMBER.sub(lambda m: f"{float(m.group()):,.0f}", text)


def _entry_line(position: PositionView) -> str:
    line = f"Entry {_level(position.entry_price)} · mark {_level(position.mark_price)}"
    if position.move_since_entry_pct is not None:
        line += f" ({position.move_since_entry_pct:+.1f}% since entry)"
    return line


def _how_line(trade: ActionView) -> str | None:
    if trade.execution is None:
        return None
    style = EXECUTION_TEXT[ExecutionStyle(trade.execution)]
    return f"How: {style} · {trade.fills} fill{'' if trade.fills == 1 else 's'}"


def _market_line(position: PositionView) -> str | None:
    parts: list[str] = []
    market = position.market
    if market:
        parts.append(f"funding {market.funding_rate_hourly_pct:+.4f}%/h{' (pays)' if market.pays_funding else ''}")
        if market.oi_share_pct is not None:
            parts.append(f"OI share {market.oi_share_pct:.1f}%")
    tier = next((t for t in position.slippage.tiers if t.notional_usd == COPY_TIER_USD), None) if position.slippage else None
    if tier is not None:
        cost = f"≈ {tier.bps:.1f} bps" if tier.bps is not None else "beyond the visible book"
        parts.append(f"copy ${COPY_TIER_USD // 1000}k {cost}")
    return f"Market: {' · '.join(parts)}" if parts else None


def _exit_text(order: OrderView) -> str:
    label = EXIT_LABEL[order.kind]
    if order.kind is OrderKind.TRAILING_STOP:
        clause = order.condition.split(",")[0].strip()
        return f"{label}, {escape(_thousands(clause[:1].lower() + clause[1:]))}" if clause else label
    reference = order.trigger_price if order.trigger_price is not None else order.limit_price
    if reference is None:
        return label
    away = f" ({order.distance_pct:.1f}% away)" if order.distance_pct is not None else ""
    return f"{label} {_level(reference)}{away}"


def _exit_line(position: PositionView) -> str | None:
    exits = [_exit_text(o) for o in position.orders if o.kind in EXIT_LABEL][:MAX_EXIT_LINES]
    return f"Exit: {' · '.join(exits)}" if exits else None


def alert_context_lines(alert: Alert) -> list[str]:
    """Extra lines for position alerts: how the whale entered, where they exit, whether copying is chasing."""
    position = alert.position
    if alert.kind not in POSITION_ALERTS or position is None:
        return []
    lines = [
        _entry_line(position),
        _how_line(alert.trade) if alert.trade else None,
        _market_line(position),
        _exit_line(position),
    ]
    return [line for line in lines if line]


def latency_text(latency_ms: int) -> str:
    seconds = max(latency_ms, 0) / 1000
    return f"{seconds:.1f}s" if seconds < 60 else f"{seconds / 60:.1f}m"


def alert_message(alert: Alert, latency_ms: int | None = None) -> str:
    wallet = alert.wallet
    header = f"<b>{escape(wallet.label)}</b>{BTC_TAG if wallet.is_btc else ''}"
    link = f'<a href="{EXPLORER_URL.format(address=wallet.address)}">explorer</a>'
    lines = [f"{header} {_ALERT_RENDERERS[alert.kind](alert)}", *alert_context_lines(alert)]
    if latency_ms is not None and alert.kind in POSITION_ALERTS:
        lines.append(f"⏱ {latency_text(latency_ms)} after exchange update")
    lines.append(f"<i>{utc_clock(alert.time_ms)}</i> · {link}")
    return "\n".join(lines)
