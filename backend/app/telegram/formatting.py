"""Telegram message rendering (HTML parse mode). Pure functions: data in, string out."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from html import escape

from app.domain.alerts import Alert, AlertKind
from app.domain.models import ActionKind, RiskLevel, Side
from app.domain.views import ActionView, DashboardView, WalletView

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


def status_message(dashboard: DashboardView, wallets: Iterable[WalletView], title: str, dashboard_url: str) -> str:
    now = dashboard.generated_at_ms
    blocks = [wallet_block(view, now) for view in wallets]
    feed = dashboard.feed
    footer = f"<i>{utc_clock(now)} · feed: {escape(feed.mode)}{'' if feed.connected else ' (degraded)'}</i>"
    parts = [f"<b>{escape(title)}</b> <i>(closest to liquidation first)</i>", *blocks, footer]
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


def alert_message(alert: Alert) -> str:
    wallet = alert.wallet
    header = f"<b>{escape(wallet.label)}</b>{BTC_TAG if wallet.is_btc else ''}"
    link = f'<a href="{EXPLORER_URL.format(address=wallet.address)}">explorer</a>'
    return f"{header} {_ALERT_RENDERERS[alert.kind](alert)}\n<i>{utc_clock(alert.time_ms)}</i> · {link}"
