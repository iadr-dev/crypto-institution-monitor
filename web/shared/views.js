// View components shared by the web dashboard and the mobile PWA, so both surfaces speak one
// visual language. Every builder tolerates missing or null whale-intel fields and shows "—".

import { agoElement, h } from "./dom.js";
import {
  executionLabel,
  kindLabel,
  orderKindLabel,
  riskLabel,
  sideLabel,
  stanceLabel,
  t,
  tradeSideLabel,
  walletName,
  walletNameByLabel,
} from "./i18n.js";
import {
  NA,
  bps,
  count,
  explorerUrl,
  fundingRate,
  kindClass,
  meterFill,
  num,
  percent,
  pnlClass,
  price,
  quantity,
  riskClass,
  shortAddress,
  sideClass,
  stanceClass,
  toneClass,
  usd,
} from "./format.js";
import { sparkline } from "./sparkline.js";

const list = (value) => (Array.isArray(value) ? value : []);

// --- small parts ------------------------------------------------------------------------------

export const sidePill = (side) => h("span", { class: `side ${sideClass(side)}` }, sideLabel(side));
export const btcBadge = () =>
  h("span", { class: "btc-badge" }, h("span", { "aria-hidden": "true" }, "₿"), h("span", { class: "sr-only" }, "BTC"));

function signedBtc(value) {
  if (value == null) return NA;
  let sign = "";
  if (value > 0) sign = "+";
  else if (value < 0) sign = "-";
  return `${sign}${quantity(value)} BTC`;
}

function kv(label, value, className = "num") {
  return h("div", { class: "kv" }, h("dt", {}, label), h("dd", { class: className }, value));
}

/** Liquidation runway: % distance, band label, and a meter that fills as liquidation nears. */
export function runway(distancePct, risk, spark = null) {
  const hasLiq = num(distancePct) != null;
  return h(
    "div",
    { class: `runway risk ${riskClass(risk)}${spark ? " has-spark" : ""}` },
    h(
      "div",
      { class: "runway-head" },
      h("span", { class: "risk-chip num" }, hasLiq ? percent(distancePct) : riskLabel("none")),
      hasLiq ? h("span", { class: "runway-label" }, `${t("pos.toLiq")} · ${riskLabel(risk)}`) : null,
    ),
    h("div", { class: "meter", "aria-hidden": "true" }, h("span", { style: { width: `${meterFill(distancePct)}%` } })),
    spark,
  );
}

/** "Am I chasing?" from move_since_entry_pct (> 0: whale in profit, you'd enter worse). */
export function chase(movePct) {
  const v = num(movePct);
  if (v == null) return { tone: "neutral", label: NA, hint: "" };
  const pct = percent(Math.abs(v));
  if (v > 0.1)
    return {
      tone: "caution",
      label: t("chase.worse", { pct }),
      hint: t("chase.worseHint", { pct }),
      arrow: "▲",
    };
  if (v < -0.1)
    return {
      tone: "good",
      label: t("chase.better", { pct }),
      hint: t("chase.betterHint", { pct }),
      arrow: "▼",
    };
  return { tone: "neutral", label: t("chase.even"), hint: t("chase.evenHint") };
}

export function chaseChip(movePct) {
  const c = chase(movePct);
  if (c.label === NA) return null;
  return h("span", { class: `chip ${toneClass(c.tone)}`, title: c.hint }, c.arrow ? `${c.arrow} ` : "", c.label);
}

/** Top 1% of the leaderboard is good, bottom 10% bad. */
function rankTone(percentile) {
  const v = num(percentile);
  if (v == null) return "neutral";
  if (v >= 99) return "good";
  return v <= 10 ? "bad" : "neutral";
}

function rankBadge(board) {
  if (num(board?.rank_pnl_30d) == null) return null;
  return h(
    "span",
    { class: `chip num ${toneClass(rankTone(board.percentile))}`, title: t("rank.title") },
    t("rank.badge", { n: count(board.rank_pnl_30d) }),
    h("span", { class: "sr-only" }, ` ${t("rank.title")}`),
  );
}

export function notice(text, kind = "info") {
  return h(
    "p",
    {
      class: `notice notice-${kind === "error" ? "error" : "info"}`,
      role: kind === "error" ? "alert" : null,
    },
    text,
  );
}

// --- BTC consensus -----------------------------------------------------------------------------

function nameGroup(labelKey, labels, wallets, tone) {
  let text = NA;
  if (Array.isArray(labels)) {
    const names = labels.map((label) => walletNameByLabel(label, wallets));
    text = names.length ? names.join(", ") : t("consensus.none");
  }
  return h("div", { class: "consensus-group" }, h("dt", { class: toneClass(tone) }, t(labelKey)), h("dd", {}, text));
}

export function consensusCard(consensus, wallets) {
  const c = consensus ?? {};
  const netBtc = num(c.net_btc);
  return h(
    "section",
    { class: "consensus card", "aria-labelledby": "consensus-title" },
    h(
      "div",
      { class: "consensus-main" },
      h("h2", { id: "consensus-title", class: "eyebrow" }, btcBadge(), " ", t("consensus.title")),
      h("p", { class: `stance ${stanceClass(c.stance)}` }, stanceLabel(c.stance)),
    ),
    h(
      "dl",
      { class: "consensus-groups" },
      nameGroup("consensus.long", c.long_wallets, wallets, "good"),
      nameGroup("consensus.short", c.short_wallets, wallets, "bad"),
      nameGroup("consensus.flat", c.flat_wallets, wallets, "neutral"),
    ),
    h(
      "dl",
      { class: "consensus-net" },
      h("dt", {}, t("consensus.net")),
      h("dd", { class: `num ${pnlClass(netBtc)}` }, signedBtc(netBtc)),
      h("dd", { class: "num dim" }, usd(c.net_usd, { signed: true })),
    ),
  );
}

// --- wallet tile -------------------------------------------------------------------------------

function lastActionText(action) {
  if (!action) return t("action.none");
  const parts = [kindLabel(action.kind), action.coin, usd(action.usd_value)].filter(Boolean);
  return parts.join(" ");
}

/**
 * The position nearest to liquidation: what the wallet-level distance and risk describe. Usually the
 * primary (largest) position, but not always, e.g. a small, highly levered side bet.
 */
function closestPosition(wallet) {
  return list(wallet.positions).find((p) => p.liq_distance_pct === wallet.liq_distance_pct) ?? wallet.primary;
}

/** History of the position whose distance the tile shows. */
function closestSparkline(wallet) {
  return sparkline(closestPosition(wallet)?.liq_distance_history, walletName(wallet));
}

/** "Liq $139.20", plus the coin when it isn't the primary position's, so the price matches the %. */
function closestLiqHint(wallet) {
  const near = closestPosition(wallet);
  if (num(near?.liquidation_price) == null) return "";
  const text = t("pos.liq", { price: price(near.liquidation_price) });
  return near.coin === wallet.primary?.coin ? text : text + " · " + near.coin;
}

/**
 * One whale in the list: a toggle button (aria-pressed) whose content is the at-a-glance read.
 * Only non-interactive content lives inside the button.
 */
export function walletTile(wallet, { selected, onSelect, controls }) {
  const p = wallet.primary;
  const others = list(wallet.positions).slice(1);
  const button = h(
    "button",
    {
      type: "button",
      class: "tile-button",
      "aria-pressed": String(Boolean(selected)),
      "aria-controls": controls,
      dataset: { focusKey: `tile:${wallet.address}` },
      on: { click: () => onSelect(wallet.address) },
    },
    h(
      "span",
      { class: "tile-head" },
      h(
        "span",
        { class: "tile-title" },
        h("span", { class: "tile-name" }, walletName(wallet), wallet.is_btc ? [" ", btcBadge()] : null),
        rankBadge(wallet.leaderboard),
      ),
      sidePill(wallet.side),
    ),
    p
      ? h(
          "span",
          { class: "tile-pos num" },
          h("span", {}, quantity(p.size, p.coin)),
          h("span", { class: "dim" }, `${usd(p.notional_usd)} · ${t("pos.lev", { n: p.leverage ?? NA })}`),
        )
      : h("span", { class: "tile-pos dim" }, t("pos.none")),
    p ? runway(wallet.liq_distance_pct, wallet.risk, closestSparkline(wallet)) : null,
    p
      ? h(
          "span",
          { class: "tile-foot" },
          h("span", { class: `num ${pnlClass(wallet.unrealized_pnl)}` }, usd(wallet.unrealized_pnl, { signed: true })),
          chaseChip(p.move_since_entry_pct),
        )
      : null,
    others.length
      ? h("span", { class: "tile-more" }, t("pos.others", { list: others.map((o) => o.coin).join(", ") }))
      : null,
    h(
      "span",
      { class: "tile-last" },
      h("span", {}, lastActionText(wallet.last_action)),
      wallet.last_action ? agoElement("span", wallet.last_action.time_ms, "faint") : null,
    ),
  );
  return h(
    "li",
    {
      class: `tile risk ${riskClass(p ? wallet.risk : "none")}${wallet.is_btc ? " is-btc" : ""}${selected ? " is-selected" : ""}`,
    },
    button,
  );
}

export function skeletonTiles(n = 4) {
  return Array.from({ length: n }, () =>
    h("li", { class: "tile skeleton", "aria-hidden": "true" }, h("span"), h("span"), h("span")),
  );
}

// --- entry check signals -----------------------------------------------------------------------

function signal(label, value, tone, hint) {
  return h(
    "li",
    { class: `signal ${toneClass(tone)}` },
    h("span", { class: "signal-label" }, label),
    h("span", { class: "signal-value num" }, value),
    hint ? h("span", { class: "signal-hint" }, hint) : null,
  );
}

function riskTone(risk) {
  if (risk === "critical") return "bad";
  if (risk === "high" || risk === "medium") return "caution";
  if (risk === "low") return "good";
  return "neutral";
}

function costTone(value) {
  if (value == null) return "neutral";
  if (value < 5) return "good";
  return value < 20 ? "neutral" : "caution";
}

function costSignal(slippage) {
  const tier = list(slippage?.tiers).find((x) => x?.notional_usd === 100000);
  if (!slippage || !tier) return signal(t("sig.cost"), NA, "neutral");
  const v = num(tier.bps);
  return v == null ? signal(t("sig.cost"), t("slip.thin"), "bad") : signal(t("sig.cost"), bps(v), costTone(v));
}

function nearestExit(orders) {
  return list(orders).find((o) => num(o?.distance_pct) != null) ?? null;
}

export function signals(wallet) {
  const p = wallet.primary;
  const c = chase(p?.move_since_entry_pct);
  const m = p?.market;
  const exit = nearestExit(p?.orders);
  let funding = signal(t("sig.funding"), NA, "neutral");
  if (m && typeof m.pays_funding === "boolean") {
    funding = signal(
      t("sig.funding"),
      `${m.pays_funding ? t("f.pays") : t("f.receives")} ${percent(m.funding_apr_pct, { digits: 1 })}`,
      m.pays_funding ? "caution" : "good",
      t("f.fundingValue", { rate: fundingRate(m.funding_rate_hourly_pct) }),
    );
  }
  return h(
    "ul",
    { class: "signals", "aria-label": t("sig.title") },
    signal(t("sig.sinceEntry"), c.label, c.tone, c.hint),
    signal(
      t("sig.runway"),
      num(wallet.liq_distance_pct) == null ? riskLabel("none") : percent(wallet.liq_distance_pct),
      riskTone(wallet.risk),
      closestLiqHint(wallet),
    ),
    funding,
    costSignal(p?.slippage),
    exit
      ? signal(
          t("sig.exit"),
          `${orderKindLabel(exit.kind)} · ${percent(exit.distance_pct)}`,
          "neutral",
          orderPriceText(exit),
        )
      : signal(t("sig.exit"), NA, "neutral"),
  );
}

// --- detail sections ---------------------------------------------------------------------------

function section(titleKey, ...body) {
  return h("section", { class: "detail-sec" }, h("h3", {}, t(titleKey)), ...body);
}

function pricesSection(p) {
  const mark = num(p.mark_price);
  const mid = num(p.mid_price);
  const gap = mark != null && mid != null && mid !== 0 ? ((mark - mid) / mid) * 10000 : null;
  return section(
    "sec.prices",
    h(
      "dl",
      { class: "kvs" },
      kv(t("f.entry"), price(p.entry_price)),
      kv(t("f.mark"), price(p.mark_price)),
      kv(t("f.mid"), price(p.mid_price)),
      kv(t("f.markMid"), gap == null ? NA : bps(gap)),
      kv(t("f.liq"), price(p.liquidation_price)),
      kv(t("f.upnl"), usd(p.unrealized_pnl, { signed: true }), `num ${pnlClass(p.unrealized_pnl)}`),
    ),
  );
}

function marketSection(m) {
  if (!m) return section("sec.market", h("p", { class: "dim" }, NA));
  const pays = typeof m.pays_funding === "boolean" ? m.pays_funding : null;
  let payTag = null;
  if (pays != null)
    payTag = h("span", { class: `chip ${pays ? "tone-caution" : "tone-good"}` }, pays ? t("f.pays") : t("f.receives"));
  return section(
    "sec.market",
    h(
      "dl",
      { class: "kvs" },
      h(
        "div",
        { class: "kv" },
        h("dt", {}, t("f.funding")),
        h("dd", { class: "num" }, t("f.fundingValue", { rate: fundingRate(m.funding_rate_hourly_pct) }), " ", payTag),
      ),
      kv(t("f.apr"), percent(m.funding_apr_pct, { digits: 2, signed: true })),
      kv(t("f.oi"), usd(m.open_interest_usd)),
      kv(t("f.oiShare"), percent(m.oi_share_pct, { digits: 2 })),
      kv(t("f.premium"), percent(m.premium_pct, { digits: 3, signed: true })),
      kv(t("f.volume"), usd(m.day_volume_usd)),
    ),
  );
}

function orderPriceText(o) {
  if (num(o.trigger_price) != null) return t("orders.trigger", { price: price(o.trigger_price) });
  if (num(o.limit_price) != null) return t("orders.limit", { price: price(o.limit_price) });
  return "";
}

function orderItem(o, coin) {
  const kind = ["stop_loss", "take_profit", "trailing_stop", "limit"].includes(o.kind) ? o.kind : "other";
  return h(
    "li",
    { class: `order order-${kind}` },
    h(
      "div",
      { class: "order-head" },
      h("span", { class: "order-kind" }, orderKindLabel(o.kind)),
      h("span", { class: "num" }, `${tradeSideLabel(o.side)} ${quantity(o.size, coin)}`),
    ),
    h(
      "div",
      { class: "order-meta num" },
      [
        orderPriceText(o),
        num(o.distance_pct) == null ? "" : t("orders.away", { pct: percent(o.distance_pct, { digits: 2 }) }),
      ]
        .filter(Boolean)
        .join(" · ") || NA,
      o.reduce_only ? h("span", { class: "chip tone-neutral" }, t("orders.reduceOnly")) : null,
    ),
    o.condition ? h("div", { class: "order-cond" }, String(o.condition)) : null,
    num(o.placed_at_ms) ? agoElement("div", o.placed_at_ms, "faint small", "orders.placed") : null,
  );
}

function ordersSection(p) {
  if (!Array.isArray(p.orders)) return section("sec.orders", h("p", { class: "dim" }, NA));
  if (!p.orders.length) return section("sec.orders", h("p", { class: "dim" }, t("orders.none")));
  return section(
    "sec.orders",
    h(
      "ul",
      { class: "orders" },
      p.orders.map((o) => orderItem(o ?? {}, p.coin)),
    ),
  );
}

function slippageSection(s) {
  if (!s) return section("sec.slippage", h("p", { class: "dim" }, t("slip.none")));
  return section(
    "sec.slippage",
    h("p", { class: "dim small" }, t("slip.side", { side: tradeSideLabel(s.side) })),
    h(
      "dl",
      { class: "kvs tiers" },
      list(s.tiers).map((tier) =>
        num(tier?.bps) == null
          ? kv(usd(tier?.notional_usd), t("slip.thin"), "num neg")
          : kv(usd(tier.notional_usd), bps(tier.bps)),
      ),
    ),
    num(s.updated_at_ms) ? agoElement("p", s.updated_at_ms, "faint small", "f.updated") : null,
  );
}

function trackSection(tr) {
  if (!tr) return section("sec.track", h("p", { class: "dim" }, NA));
  return section(
    "sec.track",
    h(
      "dl",
      { class: "kvs" },
      kv(t("f.pnl7d"), usd(tr.pnl_7d_usd, { signed: true }), `num ${pnlClass(tr.pnl_7d_usd)}`),
      kv(t("f.pnl30d"), usd(tr.pnl_30d_usd, { signed: true }), `num ${pnlClass(tr.pnl_30d_usd)}`),
      kv(t("f.pnlAll"), usd(tr.pnl_all_time_usd, { signed: true }), `num ${pnlClass(tr.pnl_all_time_usd)}`),
      kv(t("f.vol30d"), usd(tr.volume_30d_usd)),
      kv(t("f.winRate"), percent(tr.win_rate_30d_pct)),
      kv(t("f.trades30d"), count(tr.closed_trades_30d)),
    ),
    num(tr.updated_at_ms) ? agoElement("p", tr.updated_at_ms, "faint small", "f.updated") : null,
  );
}

function rankSection(board) {
  if (!board) return section("sec.rank", h("p", { class: "dim" }, t("rank.none")));
  return section(
    "sec.rank",
    h(
      "dl",
      { class: "kvs" },
      kv(t("f.rank"), t("f.rankValue", { rank: count(board.rank_pnl_30d), of: count(board.of) })),
      kv(t("f.percentile"), percent(board.percentile, { digits: 2 })),
      kv(t("f.pnl30d"), usd(board.pnl_30d_usd, { signed: true }), `num ${pnlClass(board.pnl_30d_usd)}`),
      kv(t("f.roi30d"), percent(board.roi_30d_pct, { signed: true }), `num ${pnlClass(board.roi_30d_pct)}`),
    ),
  );
}

function othersSection(positions) {
  if (!positions.length) return null;
  return section(
    "sec.other",
    h(
      "ul",
      { class: "others" },
      positions.map((o) =>
        h(
          "li",
          {},
          sidePill(o.side),
          h("span", { class: "num" }, quantity(o.size, o.coin)),
          h("span", { class: "num dim" }, usd(o.notional_usd)),
          h("span", { class: `num ${pnlClass(o.unrealized_pnl)}` }, usd(o.unrealized_pnl, { signed: true })),
        ),
      ),
    ),
  );
}

/** Full read on one whale: header, entry-check signals, then the supporting sections. */
export function walletDetail(wallet, { id, onSize } = {}) {
  const p = wallet.primary;
  const head = h(
    "header",
    { class: "detail-head" },
    h(
      "div",
      { class: "detail-title" },
      h("h2", {}, walletName(wallet), wallet.is_btc ? [" ", btcBadge()] : null),
      h(
        "a",
        {
          class: "addr num",
          href: explorerUrl(wallet.address),
          target: "_blank",
          rel: "noopener",
          title: t("pos.explorer"),
        },
        shortAddress(wallet.address),
        " ↗",
      ),
    ),
    p
      ? h(
          "p",
          { class: "detail-pos num" },
          sidePill(p.side),
          " ",
          quantity(p.size, p.coin),
          h("span", { class: "dim" }, ` · ${usd(p.notional_usd)} · ${t("pos.lev", { n: p.leverage ?? NA })}`),
        )
      : h("p", { class: "dim" }, t("pos.none")),
  );
  const body = p
    ? [
        h("h3", { class: "eyebrow" }, t("sig.title")),
        signals(wallet),
        h(
          "div",
          { class: "detail-grid" },
          pricesSection(p),
          marketSection(p.market),
          ordersSection(p),
          slippageSection(p.slippage),
          trackSection(wallet.track_record),
          rankSection(wallet.leaderboard),
          othersSection(list(wallet.positions).slice(1)),
        ),
        onSize
          ? h(
              "button",
              {
                type: "button",
                class: "btn btn-primary",
                dataset: { focusKey: `size:${wallet.address}` },
                on: { click: () => onSize(wallet.address) },
              },
              t("calc.use"),
            )
          : null,
      ]
    : [h("div", { class: "detail-grid" }, trackSection(wallet.track_record), rankSection(wallet.leaderboard))];
  return h("article", { class: `detail${wallet.is_btc ? " is-btc" : ""}`, id }, head, body);
}

// --- activity log ------------------------------------------------------------------------------

export function logItem(action, wallets) {
  const fills = num(action.fills);
  const meta = [
    action.execution ? executionLabel(action.execution) : "",
    fills != null && fills > 1 ? t("log.fills", { n: count(fills) }) : "",
  ].filter(Boolean);
  return h(
    "li",
    { class: `log-item${action.is_btc ? " is-btc" : ""}` },
    h("span", { class: `kind ${kindClass(action.kind)}` }, kindLabel(action.kind)),
    h(
      "div",
      { class: "log-body" },
      h(
        "div",
        { class: "log-line" },
        h("strong", {}, walletNameByLabel(action.wallet_label, wallets)),
        action.coin ? h("span", {}, action.coin) : null,
        h("span", { class: "num" }, usd(action.usd_value)),
        num(action.size) != null && action.coin
          ? h("span", { class: "num dim" }, quantity(action.size, action.coin))
          : null,
      ),
      h(
        "div",
        { class: "log-meta" },
        agoElement("span", action.time_ms, "faint"),
        meta.length ? h("span", { class: "exec" }, meta.join(" · ")) : null,
      ),
    ),
  );
}
