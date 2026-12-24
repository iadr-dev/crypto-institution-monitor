// Smart money: per-coin positioning of the leaderboard cohort, and the cohort itself. Shared by
// the web dashboard and the mobile PWA. `open` is the set of expanded "more" keys the app keeps,
// because these lists are rebuilt on every live update.

import { agoElement, h } from "./dom.js";
import { count, explorerUrl, num, percent, pnlClass, shortAddress, toneClass, usd } from "./format.js";
import { leanLabel, t } from "./i18n.js";
import { notice, sidePill } from "./views.js";

const TOP_COINS = 5;
const TOP_POSITIONS = 4;
const LEAN_TONES = new Map([
  ["long", "good"],
  ["short", "bad"],
  ["mixed", "caution"],
]);

const list = (value) => (Array.isArray(value) ? value : []);

function moreButton(key, hidden, { open, onToggle }) {
  const expanded = open.has(key);
  return h(
    "button",
    {
      type: "button",
      class: "more-button",
      "aria-expanded": String(expanded),
      dataset: { focusKey: `more:${key}` },
      on: { click: () => onToggle(key) },
    },
    expanded ? t("smart.less") : t("smart.more", { n: count(hidden) }),
  );
}

/** The first `limit` items, or all of them once expanded, and the toggle if there is anything to expand. */
function expandable(items, limit, key, toggles) {
  const hidden = items.length - limit;
  return {
    shown: toggles.open.has(key) ? items : items.slice(0, limit),
    button: hidden > 0 ? moreButton(key, hidden, toggles) : null,
  };
}

function cardHead(titleId, titleKey, smart) {
  return h(
    "header",
    { class: "card-head" },
    h("h2", { id: titleId }, t(titleKey)),
    smart
      ? h("span", { class: "dim" }, t("smart.subtitle", { n: count(smart.cohort_size), total: count(smart.candidates) }))
      : null,
  );
}

function loadedNote(smart) {
  const wallets = list(smart.wallets);
  const loaded = wallets.filter((w) => num(w.updated_at_ms) != null).length;
  if (loaded >= wallets.length) return null;
  return h("p", { class: "smart-note dim small" }, t("smart.partial", { loaded, total: wallets.length }));
}

/** "Long 86%" / "Short 85%" give the leading side's share; a mixed coin says which share it means. */
function leanText(coin, longShare) {
  const label = leanLabel(coin.stance);
  if (coin.stance === "mixed") return `${label} · ${t("smart.longShare", { pct: percent(longShare, { digits: 0 }) })}`;
  const share = coin.stance === "short" ? 100 - longShare : longShare;
  return `${label} ${percent(share, { digits: 0 })}`;
}

function coinRow(coin) {
  const tone = toneClass(LEAN_TONES.get(coin.stance));
  const share = Math.max(0, Math.min(100, num(coin.long_share_pct) ?? 50));
  return h(
    "li",
    { class: `coin-row ${tone}` },
    h(
      "div",
      { class: "coin-head" },
      h("strong", {}, coin.coin),
      h("span", { class: "chip" }, leanText(coin, share)),
      h("span", { class: "coin-net num" }, `${t("smart.net")} ${usd(coin.net_usd, { signed: true })}`),
    ),
    h(
      "div",
      { class: "split-bar", "aria-hidden": "true" },
      h("span", { class: "split-long", style: { width: `${share}%` } }),
      h("span", { class: "split-short", style: { width: `${100 - share}%` } }),
    ),
    h(
      "div",
      { class: "coin-legend num" },
      h("span", {}, `${t("smart.long", { n: count(coin.long_count) })} · ${usd(coin.long_usd)}`),
      h("span", {}, `${t("smart.short", { n: count(coin.short_count) })} · ${usd(coin.short_usd)}`),
    ),
  );
}

/** Top coins by notional; `smart` is null until the first leaderboard load. */
export function smartMoneyCard(smart, toggles) {
  const coins = expandable(list(smart?.coins), TOP_COINS, "coins", toggles);
  let body;
  if (!smart) body = [notice(t("smart.loading"))];
  else if (coins.shown.length) body = [h("ul", { class: "coin-rows" }, coins.shown.map(coinRow)), coins.button];
  else body = [notice(t("smart.noCoins"))];
  return h(
    "section",
    { class: "smart card", "aria-labelledby": "smart-title" },
    cardHead("smart-title", "smart.title", smart),
    body,
    smart ? loadedNote(smart) : null,
  );
}

function stat(labelKey, value, className = "num") {
  return h("div", {}, h("dt", {}, t(labelKey)), h("dd", { class: className }, value));
}

function positionRow(p) {
  return h(
    "li",
    {},
    sidePill(p.side),
    h("strong", {}, p.coin),
    h("span", { class: "num" }, usd(p.notional_usd)),
    h("span", { class: "num dim" }, t("board.liq", { pct: percent(p.liq_distance_pct) })),
  );
}

function positionList(wallet, toggles) {
  if (num(wallet.updated_at_ms) == null) return h("p", { class: "dim small" }, t("board.pending"));
  const all = list(wallet.positions);
  if (!all.length) return h("p", { class: "dim small" }, t("pos.none"));
  const positions = expandable(all, TOP_POSITIONS, wallet.address, toggles);
  return [h("ul", { class: "trader-positions" }, positions.shown.map(positionRow)), positions.button];
}

function traderItem(wallet, toggles) {
  return h(
    "li",
    { class: "trader" },
    h(
      "div",
      { class: "trader-head" },
      h("span", { class: "trader-rank num" }, `#${count(wallet.rank_roi_30d)}`),
      h(
        "a",
        {
          class: wallet.display_name ? "trader-name" : "trader-name num",
          href: explorerUrl(wallet.address),
          target: "_blank",
          rel: "noopener",
          title: t("pos.explorer"),
          dataset: { focusKey: `trader:${wallet.address}` },
        },
        wallet.display_name || shortAddress(wallet.address),
        " ↗",
      ),
    ),
    h(
      "dl",
      { class: "trader-stats" },
      stat("f.roi30d", percent(wallet.roi_30d_pct, { signed: true }), `num ${pnlClass(wallet.roi_30d_pct)}`),
      stat("f.pnl30d", usd(wallet.pnl_30d_usd, { signed: true }), `num ${pnlClass(wallet.pnl_30d_usd)}`),
      stat("board.account", usd(wallet.account_value_usd)),
    ),
    positionList(wallet, toggles),
  );
}

/** The cohort, best 30-day ROI first. Read-only. */
export function leaderboardList(smart, toggles) {
  return h(
    "section",
    { class: "board card", "aria-labelledby": "board-title" },
    cardHead("board-title", "board.title", smart),
    smart
      ? [
          h(
            "div",
            { class: "board-about dim small" },
            h("p", {}, t("board.about")),
            num(smart.updated_at_ms) ? agoElement("p", smart.updated_at_ms, "faint", "f.updated") : null,
          ),
          h(
            "ol",
            { class: "traders" },
            list(smart.wallets).map((wallet) => traderItem(wallet, toggles)),
          ),
        ]
      : notice(t("smart.loading")),
  );
}
