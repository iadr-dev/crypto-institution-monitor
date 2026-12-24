// Formatting helpers shared by the web dashboard and the mobile PWA.

const SUFFIXES = [
  [1e9, "B"],
  [1e6, "M"],
  [1e3, "K"],
];

export function usd(value, { signed = false } = {}) {
  if (value == null || Number.isNaN(value)) return "—";
  const sign = value < 0 ? "-" : signed && value > 0 ? "+" : "";
  const magnitude = Math.abs(value);
  for (const [threshold, suffix] of SUFFIXES) {
    if (magnitude >= threshold) return `${sign}$${(magnitude / threshold).toFixed(2)}${suffix}`;
  }
  return `${sign}$${magnitude.toFixed(0)}`;
}

export function price(value) {
  if (value == null) return "—";
  const digits = value >= 10 ? 2 : value >= 1 ? 4 : 6;
  return `$${value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
}

export function quantity(value, coin) {
  const magnitude = Math.abs(value);
  const text =
    magnitude >= 1e6
      ? `${(magnitude / 1e6).toFixed(2)}M`
      : magnitude.toLocaleString("en-US", { maximumFractionDigits: magnitude >= 1 ? 2 : 4 });
  return `${text} ${escapeHtml(coin)}`;
}

export function percent(value) {
  return value == null ? "—" : `${value.toFixed(1)}%`;
}

export function ago(timeMs, nowMs = Date.now()) {
  if (!timeMs) return "—";
  const seconds = Math.max(0, Math.round((nowMs - timeMs) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m ago`;
}

export function shortAddress(address) {
  return `${address.slice(0, 6)}…${address.slice(-4)}`;
}

export function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

export function explorerUrl(address) {
  return `https://app.hyperliquid.xyz/explorer/address/${address}`;
}

export const RISK_LABEL = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
  none: "No liq",
};

export function actionSummary(action) {
  if (!action) return "No activity in 24h";
  const subject = action.coin ? `${action.coin} ` : "";
  return `${action.kind} ${subject}${usd(action.usd_value)}`;
}

/** Width of the liquidation-distance meter: 0% distance = full bar (danger), >=50% = empty. */
export function meterFill(distancePct) {
  if (distancePct == null) return 0;
  return Math.max(4, Math.min(100, 100 - distancePct * 2));
}

/** Refresh every element carrying data-ago="<epoch ms>" once per second. */
export function startAgoTicker(root = document) {
  const tick = () => {
    const now = Date.now();
    root.querySelectorAll("[data-ago]").forEach((el) => {
      el.textContent = ago(Number(el.dataset.ago), now);
    });
  };
  tick();
  return setInterval(tick, 1000);
}
