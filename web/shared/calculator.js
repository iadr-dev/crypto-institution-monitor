// Feature 9: position-size calculator. Browser only, no API calls. `sizePosition` is the pure
// maths; `createCalculator` is the form, built once so typing survives live data updates.

import { h } from "./dom.js";
import { t, walletName } from "./i18n.js";
import { NA, bps, num, percent, price, quantity, usd, usdWhole } from "./format.js";

const STORE_KEY = "whale-monitor.calc";
const DEFAULTS = { account: 10000, riskPct: 1, leverage: 3 };

/** The stop sits this far along the way from mark to the whale's liquidation price. */
export const STOP_FRACTION = 0.8;

/**
 * Hyperliquid max leverage per coin; maintenance margin is half the initial margin at max
 * leverage, i.e. 1 / (2 * max). Unknown coins assume 10x, the conservative end.
 */
const MAX_LEVERAGE = { BTC: 40, ETH: 25, SOL: 20, XRP: 20, HYPE: 10 };
/** The exchange's limit for this position (from the API), falling back to a static table. */
export const maxLeverage = (p) => p.max_leverage ?? MAX_LEVERAGE[p.coin] ?? 10;

/** True for a finite number above zero; rejects NaN, which a bare `x > 0` check would also reject but less obviously. */
const isPositive = (value) => Number.isFinite(value) && value > 0;

/** +1 for long, -1 for short, 0 for anything else. */
function sideDirection(side) {
  if (side === "Long") return 1;
  if (side === "Short") return -1;
  return 0;
}

/**
 * @param {object} p           the wallet's primary PositionView
 * @param {{account:number, riskPct:number, leverage:number}} input
 * @returns {{error:string}|object}
 */
export function sizePosition(p, { account, riskPct, leverage }) {
  const mark = num(p?.mark_price);
  const whaleLiq = num(p?.liquidation_price);
  const dir = sideDirection(p?.side);
  if (!isPositive(account) || !isPositive(riskPct) || !Number.isFinite(leverage) || leverage < 1) return { error: "invalid" };
  if (!dir || !isPositive(mark)) return { error: "noWallet" };
  if (whaleLiq == null) return { error: "noLiq" };
  if ((whaleLiq - mark) * dir >= 0) return { error: "liqReached" }; // mark is at or past the whale's liquidation

  const stop = mark + STOP_FRACTION * (whaleLiq - mark);
  const stopPct = Math.abs(mark - stop) / mark;
  const targetRisk = (account * riskPct) / 100;
  const wanted = targetRisk / stopPct;
  const maxNotional = account * leverage;
  const notional = Math.min(wanted, maxNotional);

  const mmr = 1 / (2 * maxLeverage(p));
  const yourLiq = dir > 0 ? (mark * (1 - 1 / leverage)) / (1 - mmr) : (mark * (1 + 1 / leverage)) / (1 + mmr);

  return {
    dir,
    mark,
    whaleLiq,
    stop,
    stopPct: stopPct * 100,
    notional,
    coins: notional / mark,
    margin: notional / leverage,
    lossAtStop: notional * stopPct,
    capped: wanted > maxNotional,
    yourLiq,
    liqBeforeWhale: (yourLiq - whaleLiq) * dir > 0,
    liqBeforeStop: (yourLiq - stop) * dir >= 0,
    overMaxLeverage: leverage > maxLeverage(p),
    slippage: slippageFor(p.slippage, notional),
    chasingPct: num(p.move_since_entry_pct) > 0 ? p.move_since_entry_pct : null,
  };
}

/** The first measured tier at least as large as `notional`. */
export function slippageFor(slippage, notional) {
  const tiers = (Array.isArray(slippage?.tiers) ? slippage.tiers : [])
    .filter((tier) => num(tier?.notional_usd) != null)
    .sort((a, b) => a.notional_usd - b.notional_usd);
  if (!tiers.length) return { status: "unknown" };
  const tier = tiers.find((x) => x.notional_usd >= notional);
  if (tier) return num(tier.bps) == null ? { status: "thin", tier } : { status: "ok", tier, bps: tier.bps };
  const largest = tiers.at(-1);
  return num(largest.bps) == null ? { status: "thin", tier: largest } : { status: "beyond", tier: largest };
}

function loadInputs() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORE_KEY) ?? "{}");
    return Object.fromEntries(
      Object.entries(DEFAULTS).map(([k, v]) => [k, Number.isFinite(saved?.[k]) ? saved[k] : v]),
    );
  } catch {
    return { ...DEFAULTS };
  }
}

const row = (label, value, hint, className = "num") =>
  h(
    "div",
    { class: "kv" },
    h("dt", {}, label),
    h("dd", { class: className }, value, hint ? h("small", {}, hint) : null),
  );

/**
 * @param {{withPicker?: boolean, onPick?: (address: string) => void}} options
 * @returns {{element: HTMLElement, update: (wallets: object[], selected: string|null) => void}}
 */
export function createCalculator({ withPicker = false, onPick } = {}) {
  const values = loadInputs();
  let wallet = null;
  let flatSelection = null; // the selected whale when it has no position (web only: no picker to fall back on)
  let pickerKeys = "";

  const labels = {};
  const field = (key, labelKey, attrs) => {
    const id = `calc-${key}`;
    labels[key] = h("label", { for: id }, t(labelKey));
    labels[key].dataset.labelKey = labelKey;
    const input = h("input", {
      id,
      type: "number",
      inputmode: "decimal",
      value: values[key],
      ...attrs,
    });
    input.addEventListener("input", () => {
      values[key] = input.value === "" ? Number.NaN : Number(input.value);
      if (Number.isFinite(values[key])) localStorage.setItem(STORE_KEY, JSON.stringify(values));
      renderResult();
    });
    return h("div", { class: "field" }, labels[key], input);
  };

  const picker = h("select", { id: "calc-wallet" });
  picker.addEventListener("change", () => onPick?.(picker.value));
  const pickerLabel = h("label", { for: "calc-wallet" });
  const title = h("h2", { id: "calc-title" });
  const subtitle = h("p", { class: "calc-sub" });
  const method = h("p", { class: "calc-method" });
  const result = h("div", { class: "calc-result" });

  const element = h(
    "section",
    { class: "calc card", "aria-labelledby": "calc-title" },
    h("header", { class: "card-head" }, title, subtitle),
    h(
      "form",
      { class: "calc-form", on: { submit: (e) => e.preventDefault() } },
      withPicker ? h("div", { class: "field field-wide" }, pickerLabel, picker) : null,
      field("account", "calc.account", { min: 0, step: 100 }),
      field("riskPct", "calc.risk", { min: 0, max: 100, step: 0.1 }),
      field("leverage", "calc.leverage", { min: 1, max: 100, step: 1 }),
    ),
    result,
    method,
  );

  function renderResult() {
    if (flatSelection) {
      result.replaceChildren(h("p", { class: "notice" }, t("calc.selectedFlat", { name: walletName(flatSelection) })));
      return;
    }
    const p = wallet?.primary;
    const r = sizePosition(p, values);
    if (r.error) {
      result.replaceChildren(h("p", { class: "notice" }, t(`calc.${r.error}`)));
      return;
    }
    const warnings = [];
    if (r.liqBeforeStop) warnings.push(t("calc.warnLiqBeforeStop"));
    else if (r.liqBeforeWhale)
      warnings.push(
        t("calc.warnLiqBeforeWhale", {
          you: price(r.yourLiq),
          whale: price(r.whaleLiq),
        }),
      );
    if (r.overMaxLeverage) warnings.push(t("calc.warnMaxLev", { n: maxLeverage(p) }));
    if (r.capped) warnings.push(t("calc.warnCapped", { usd: usdWhole(r.lossAtStop) }));
    if (r.slippage.status === "thin") warnings.push(t("calc.warnThin", { usd: usdWhole(r.notional) }));
    if (r.slippage.status === "beyond")
      warnings.push(
        t("calc.warnBeyond", {
          usd: usdWhole(r.notional),
          tier: usd(r.slippage.tier.notional_usd),
        }),
      );
    if (r.chasingPct != null) warnings.push(t("calc.warnChasing", { pct: percent(r.chasingPct) }));

    let slip = NA;
    if (r.slippage.status === "ok") slip = bps(r.slippage.bps);
    else if (r.slippage.status === "thin") slip = t("slip.thin");

    result.replaceChildren(
      ...[
        h(
          "dl",
          { class: "kvs calc-kvs" },
          row(t("calc.size"), quantity(r.coins, p.coin), usdWhole(r.notional), "num strong"),
          row(t("calc.entry"), price(r.mark)),
          row(
            t("calc.stop"),
            price(r.stop),
            t("calc.stopHint", {
              pct: percent(r.stopPct),
              liq: price(r.whaleLiq),
            }),
          ),
          row(t("calc.yourLiq"), price(r.yourLiq), null, `num ${r.liqBeforeWhale || r.liqBeforeStop ? "neg" : ""}`),
          row(t("calc.riskAmount"), usdWhole(r.lossAtStop)),
          row(t("calc.margin"), usdWhole(r.margin)),
          row(t("calc.slip"), slip),
        ),
        warnings.length
          ? h(
              "ul",
              { class: "warnings" },
              warnings.map((w) => h("li", {}, w)),
            )
          : null,
      ].filter(Boolean),
    );
  }

  function renderPicker(wallets) {
    const options = wallets.filter((w) => w.primary);
    const keys = options.map((w) => `${w.address}:${walletName(w)}`).join("|") + `#${t("calc.wallet")}`;
    if (keys !== pickerKeys) {
      pickerKeys = keys;
      picker.replaceChildren(
        ...options.map((w) => h("option", { value: w.address }, `${walletName(w)} · ${w.primary.coin}`)),
      );
    }
    if (wallet) picker.value = wallet.address;
  }

  function update(wallets, selected) {
    title.textContent = t("calc.title");
    subtitle.textContent = t("calc.subtitle");
    method.textContent = t("calc.method");
    pickerLabel.textContent = t("calc.wallet");
    Object.values(labels).forEach((label) => (label.textContent = t(label.dataset.labelKey)));
    const list = Array.isArray(wallets) ? wallets : [];
    const chosen = list.find((w) => w.address === selected);
    // Without a picker the user chose this whale in the list, so never silently size a different one.
    flatSelection = !withPicker && chosen && !chosen.primary ? chosen : null;
    if (flatSelection) wallet = null;
    else if (chosen?.primary) wallet = chosen;
    else wallet = list.find((w) => w.primary) ?? null;
    if (withPicker) renderPicker(list);
    renderResult();
  }

  return { element, update, selected: () => wallet?.address ?? null };
}
