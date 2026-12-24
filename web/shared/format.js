// Text formatting shared by the web dashboard and the mobile PWA. Every helper returns plain text
// (markup is built with dom.js), takes possibly-null API values, and returns "—" for missing data.
// Numbers follow the current language through Intl (en-US, zh-TW or zh-CN).

import { locale, t } from "./i18n.js";

export const NA = "—";

/** The value if it is a finite number, else null. Every formatter funnels through this. */
export const num = (value) => (typeof value === "number" && Number.isFinite(value) ? value : null);

const formatters = new Map();
function nf(options) {
  const key = `${locale()}|${JSON.stringify(options)}`;
  if (!formatters.has(key)) formatters.set(key, new Intl.NumberFormat(locale(), options));
  return formatters.get(key);
}

const USD = {
  style: "currency",
  currency: "USD",
  currencyDisplay: "narrowSymbol",
};

/** Compact money: "$21.3M" in English, "$2130萬" in zh-TW, "$2130万" in zh-CN. */
export function usd(value, { signed = false } = {}) {
  const v = num(value);
  if (v == null) return NA;
  const compact = Math.abs(v) >= 1000;
  return nf({
    ...USD,
    notation: compact ? "compact" : "standard",
    maximumFractionDigits: compact ? 2 : 0,
    minimumFractionDigits: 0,
    signDisplay: signed ? "exceptZero" : "auto",
  }).format(v);
}

/** Whole dollars, for amounts the user typed or will act on: "$12,500". */
export function usdWhole(value) {
  const v = num(value);
  return v == null ? NA : nf({ ...USD, maximumFractionDigits: 0 }).format(v);
}

export function price(value) {
  const v = num(value);
  if (v == null) return NA;
  let digits = 6;
  if (Math.abs(v) >= 10) digits = 2;
  else if (Math.abs(v) >= 1) digits = 4;
  return nf({
    ...USD,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(v);
}

export function quantity(value, coin) {
  const v = num(value);
  if (v == null) return NA;
  const magnitude = Math.abs(v);
  const text =
    magnitude >= 1e6
      ? nf({ notation: "compact", maximumFractionDigits: 2 }).format(magnitude)
      : nf({ maximumFractionDigits: magnitude >= 1 ? 2 : 4 }).format(magnitude);
  return coin ? `${text} ${coin}` : text;
}

export function count(value) {
  const v = num(value);
  return v == null ? NA : nf({ maximumFractionDigits: 0 }).format(v);
}

/** 2.5 -> "2.5%" (API percentages are already x100). */
export function percent(value, { digits = 1, signed = false } = {}) {
  const v = num(value);
  if (v == null) return NA;
  return nf({
    style: "percent",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
    signDisplay: signed ? "exceptZero" : "auto",
  }).format(v / 100);
}

/** Hourly funding is tiny (0.00125 = 0.00125%/h); four decimals keep it meaningful. */
export const fundingRate = (value) => percent(value, { digits: 4, signed: true });

export function bps(value) {
  const v = num(value);
  return v == null
    ? NA
    : t("slip.bps", {
        bps: nf({ maximumFractionDigits: 1, minimumFractionDigits: 1 }).format(v),
      });
}

export function ago(timeMs, nowMs = Date.now()) {
  const time = num(timeMs);
  if (!time) return NA;
  const seconds = Math.max(0, Math.round((nowMs - time) / 1000));
  if (seconds < 60) return t("ago.s", { n: seconds });
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return t("ago.m", { n: minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return t("ago.h", { h: hours, m: minutes % 60 });
  return t("ago.d", { n: Math.floor(hours / 24) });
}

export function shortAddress(address) {
  const a = String(address ?? "");
  return a.length > 12 ? `${a.slice(0, 6)}…${a.slice(-4)}` : a;
}

export function explorerUrl(address) {
  return `https://app.hyperliquid.xyz/explorer/address/${encodeURIComponent(String(address ?? ""))}`;
}

// --- API values -> CSS classes -------------------------------------------------------------
// Each helper maps a value onto a fixed set of class names with a neutral fallback, so
// unexpected values can't produce arbitrary classes.

export function riskClass(risk) {
  switch (risk) {
    case "critical":
      return "risk-critical";
    case "high":
      return "risk-high";
    case "medium":
      return "risk-medium";
    case "low":
      return "risk-low";
    default:
      return "risk-none";
  }
}

export function sideClass(side) {
  switch (side) {
    case "Long":
      return "side-long";
    case "Short":
      return "side-short";
    default:
      return "side-flat";
  }
}

export function kindClass(kind) {
  switch (kind) {
    case "Opened":
    case "Added":
      return "kind-grow";
    case "Reduced":
    case "Closed":
      return "kind-shrink";
    case "Flipped":
      return "kind-flip";
    case "Deposit":
      return "kind-in";
    case "Withdrawal":
      return "kind-out";
    default:
      return "kind-other";
  }
}

export function stanceClass(stance) {
  switch (stance) {
    case "all_long":
      return "tone-good";
    case "all_short":
      return "tone-bad";
    case "split":
      return "tone-caution";
    default:
      return "tone-neutral";
  }
}

/** Tone of a signal: good / caution / bad / neutral. */
export function toneClass(tone) {
  switch (tone) {
    case "good":
      return "tone-good";
    case "caution":
      return "tone-caution";
    case "bad":
      return "tone-bad";
    default:
      return "tone-neutral";
  }
}

/** CSS class for a PnL figure: green when positive, red when negative. */
export function pnlClass(value) {
  const v = num(value);
  if (v > 0) return "pos";
  if (v < 0) return "neg";
  return "dim";
}

/** Width of the liquidation-distance meter: 0% distance = full bar (danger), >=50% = empty. */
export function meterFill(distancePct) {
  const v = num(distancePct);
  if (v == null) return 0;
  return Math.max(4, Math.min(100, 100 - v * 2));
}

/** Refresh every element carrying data-ago="<epoch ms>" once per second. */
export function startAgoTicker(root = document) {
  const tick = () => {
    const now = Date.now();
    root.querySelectorAll("[data-ago]").forEach((el) => {
      const text = ago(Number(el.dataset.ago), now);
      el.textContent = el.dataset.agoKey ? t(el.dataset.agoKey, { ago: text }) : text;
    });
  };
  tick();
  return setInterval(tick, 1000);
}
