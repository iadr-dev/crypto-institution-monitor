// EN / Traditional Chinese (Taiwan) / Simplified Chinese messages and the current language, shared by both UIs.
// Tables live in ./i18n/<lang>.js. To add a string: add the same key to all three, then call t("key") in code, or put
// data-i18n="key" (text) / data-i18n-aria-label="key" (aria-label) on static markup.
// API enum values never reach the screen: the *Label helpers map them onto fixed keys.
// Wallet display names are `wallet.<lowercase address>` keys (addresses don't change, labels can);
// a wallet without one shows its API label. To name a wallet, add one line to each table file.

const LANG_KEY = "whale-monitor.lang";
export const LANGS = ["en", "zh-TW", "zh-CN"];

// One table per language, fetched only when it is needed. Literal specifiers: the server and
// scripts/check_i18n.mjs read them.
const LOADERS = {
  en: () => import("./i18n/en.js"),
  "zh-TW": () => import("./i18n/zh-TW.js"),
  "zh-CN": () => import("./i18n/zh-CN.js"),
};
const tables = {};

async function loadTable(lang) {
  tables[lang] ??= (await LOADERS[lang]()).default;
}

const LOCALE = { en: "en-US", "zh-TW": "zh-TW", "zh-CN": "zh-CN" };

const TRADITIONAL_REGIONS = new Set(["tw", "hk", "mo"]);
const SIMPLIFIED_REGIONS = new Set(["cn", "sg"]);

/** The first preferred language: Chinese by script, else by region (bare "zh" is Simplified); English otherwise. */
export function detectLang(languages = navigator.languages ?? [navigator.language]) {
  const [language, ...subtags] = String(languages[0] ?? "").toLowerCase().split("-");
  if (language !== "zh") return "en";
  if (subtags.includes("hant")) return "zh-TW";
  if (subtags.includes("hans")) return "zh-CN";
  if (subtags.some((tag) => TRADITIONAL_REGIONS.has(tag))) return "zh-TW";
  return !subtags.length || subtags.some((tag) => SIMPLIFIED_REGIONS.has(tag)) ? "zh-CN" : "en";
}

function storedLang() {
  const saved = localStorage.getItem(LANG_KEY);
  return LANGS.includes(saved) ? saved : null;
}

let current = storedLang() ?? detectLang();
let requested = current;
await loadTable(current); // before anything renders
const listeners = new Set();

export const getLang = () => current;
/** BCP 47 locale for Intl formatters. */
export const locale = () => LOCALE[current];

/** Loads the language's table, then tells the listeners to re-render. The latest call wins. */
export async function setLang(lang) {
  if (!LANGS.includes(lang)) return;
  requested = lang;
  if (lang === current) return;
  try {
    await loadTable(lang);
  } catch {
    return; // offline or mid-deploy: stay in the current language
  }
  if (requested !== lang) return;
  current = lang;
  localStorage.setItem(LANG_KEY, lang);
  listeners.forEach((fn) => fn(lang));
}

export function onLangChange(fn) {
  listeners.add(fn);
}

/** Message for `key` in the current language, with {name} placeholders filled from `vars`. */
export function t(key, vars = {}) {
  const template = tables[current][key] ?? key;
  return template.replaceAll(/\{(\w+)\}/g, (_, name) => String(vars[name] ?? ""));
}

/** Translate static markup and set <html lang> and the document title. */
export function translateStatic(root = document) {
  document.documentElement.lang = current;
  document.title = t(root.documentElement?.dataset.titleKey ?? "app.title");
  root.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = t(el.dataset.i18n);
  });
  root.querySelectorAll("[data-i18n-aria-label]").forEach((el) => {
    el.setAttribute("aria-label", t(el.dataset.i18nAriaLabel));
  });
}

// --- wallet names ------------------------------------------------------------------------------

/** The wallet's display name in the current language, else its API label. */
export function walletName(wallet) {
  const key = `wallet.${String(wallet?.address ?? "").toLowerCase()}`;
  return tables[current][key] ?? wallet?.label ?? "";
}

/** Same, where the API only gives a label (activity log, consensus lists): resolved through the dashboard's wallets. */
export function walletNameByLabel(label, wallets) {
  const wallet = Array.isArray(wallets) ? wallets.find((w) => w.label === label) : null;
  return walletName(wallet ?? { label });
}

// --- API enums -> labels ----------------------------------------------------------------------
// Fixed allow-lists, so an unexpected API string gets a neutral label instead of being shown.

const pick = (prefix, allowed, value, fallback) => t(`${prefix}.${allowed.includes(value) ? value : fallback}`);

export const sideLabel = (side) => pick("side", ["Long", "Short", "Flat"], side, "Flat");
export const riskLabel = (risk) => pick("risk", ["critical", "high", "medium", "low", "none"], risk, "none");
export const kindLabel = (kind) =>
  pick("kind", ["Opened", "Added", "Reduced", "Closed", "Flipped", "Deposit", "Withdrawal"], kind, "unknown");
export const executionLabel = (value) => pick("exec", ["taker", "maker", "twap", "mixed"], value, "mixed");
export const orderKindLabel = (kind) =>
  pick("orderKind", ["stop_loss", "take_profit", "trailing_stop", "limit"], kind, "unknown");
export const tradeSideLabel = (side) => pick("tradeSide", ["buy", "sell"], side, "unknown");
export const TRENDS = new Set(["safer", "riskier", "flat"]);
export const trendLabel = (trend) => t(`trend.${TRENDS.has(trend) ? trend : "flat"}`);
export const leanLabel = (stance) => pick("lean", ["long", "short", "mixed"], stance, "unknown");
export const stanceLabel = (stance) =>
  pick("stance", ["all_long", "all_short", "split", "all_flat"], stance, "unknown");
export const modeLabel = (mode) => (mode === "live" || mode === "demo" ? t(`mode.${mode}`) : "");
