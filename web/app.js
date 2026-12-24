import { connectDashboard } from "./shared/api.js";
import { agoElement, h } from "./shared/dom.js";
import {
  RISK_LABEL,
  actionSummary,
  ago,
  explorerUrl,
  kindClass,
  meterFill,
  otherPositionsText,
  percent,
  pnlClass,
  price,
  quantity,
  riskClass,
  shortAddress,
  sideClass,
  startAgoTicker,
  usd,
} from "./shared/format.js";

const FILTER_KEY = "whale-monitor.filter";
const STATUS_TEXT = { live: "Live", polling: "Polling", offline: "Offline" };

const state = {
  dashboard: null,
  filter: new URLSearchParams(location.search).get("filter") || localStorage.getItem(FILTER_KEY) || "all",
  connection: "offline",
};

const $ = (id) => document.getElementById(id);

function visibleWallets() {
  const wallets = state.dashboard?.wallets ?? [];
  return state.filter === "btc" ? wallets.filter((w) => w.is_btc) : wallets;
}

function visibleActions() {
  const actions = state.dashboard?.actions ?? [];
  return state.filter === "btc" ? actions.filter((a) => a.is_btc) : actions;
}

// --- rendering ------------------------------------------------------------------------------

function positionCell(p, others) {
  if (!p) return [h("span", { class: "dim" }, "No open position")];
  return [
    h("div", { class: "num" }, quantity(p.size, p.coin)),
    h("div", { class: "dim num" }, `${usd(p.notional_usd)} · ${p.leverage}x`),
    h("div", { class: "faint num small" }, `entry ${price(p.entry_price)}`),
    others.length ? h("div", { class: "more" }, otherPositionsText(others)) : null,
  ];
}

function liquidationCell(wallet, p) {
  if (!p?.liquidation_price) return [h("span", { class: "dim" }, p ? "No liquidation price" : "—")];
  return [
    h(
      "div",
      { class: "risk-line" },
      h("span", { class: "risk-chip num" }, percent(wallet.liq_distance_pct)),
      " ",
      h("span", { class: "dim" }, RISK_LABEL[wallet.risk] ?? RISK_LABEL.none),
    ),
    h("div", { class: "meter" }, h("span", { style: { width: `${meterFill(wallet.liq_distance_pct)}%` } })),
    h("div", { class: "dim num small" }, `liq ${price(p.liquidation_price)}`),
    h("div", { class: "faint num small" }, `mark ${price(p.mark_price)}`),
  ];
}

function walletRow(wallet) {
  const p = wallet.primary;
  const action = wallet.last_action;
  return h(
    "tr",
    { class: `risk ${riskClass(wallet.risk)}${wallet.is_btc ? " is-btc" : ""}` },
    h(
      "td",
      { "data-label": "Wallet" },
      h("div", { class: "wallet-name" }, wallet.label, wallet.is_btc ? [" ", h("span", { class: "btc-badge" }, "₿ BTC")] : null),
      h(
        "a",
        { class: "faint num small", href: explorerUrl(wallet.address), target: "_blank", rel: "noopener" },
        shortAddress(wallet.address),
      ),
    ),
    h("td", { "data-label": "Side" }, h("span", { class: `side ${sideClass(wallet.side)}` }, wallet.side)),
    h("td", { "data-label": "Position" }, positionCell(p, wallet.positions.slice(1))),
    h(
      "td",
      { "data-label": "uPnL", class: `right num ${pnlClass(wallet.unrealized_pnl)}` },
      p ? usd(wallet.unrealized_pnl, { signed: true }) : "—",
    ),
    h("td", { "data-label": "Liq. distance", class: "liq" }, liquidationCell(wallet, p)),
    h(
      "td",
      { "data-label": "Last action" },
      h("div", {}, actionSummary(action)),
      action ? agoElement("div", action.time_ms, "faint small", ago) : null,
    ),
    agoElement("td", wallet.updated_at_ms, "right faint small", ago),
  );
}

function logItem(action) {
  const size = action.size != null && action.coin ? ` · ${quantity(action.size, action.coin)}` : "";
  return h(
    "li",
    { class: `log-item${action.is_btc ? " is-btc" : ""}` },
    h("span", { class: `kind ${kindClass(action.kind)}` }, action.kind),
    h(
      "div",
      { class: "log-body" },
      h(
        "div",
        {},
        h("strong", {}, action.wallet_label),
        action.coin ? ` ${action.coin} ` : " ",
        h("span", { class: "num" }, usd(action.usd_value)),
        h("span", { class: "dim num" }, size),
      ),
      agoElement("div", action.time_ms, "faint small", ago),
    ),
  );
}

function renderSummary(wallets, actions) {
  const notional = wallets.reduce((sum, w) => sum + w.positions.reduce((s, p) => s + p.notional_usd, 0), 0);
  const pnl = wallets.reduce((sum, w) => sum + w.unrealized_pnl, 0);
  const closest = wallets.find((w) => w.liq_distance_pct != null);
  $("stat-notional").textContent = usd(notional);
  $("stat-pnl").textContent = usd(pnl, { signed: true });
  $("stat-pnl").className = `stat-value num ${pnl >= 0 ? "pos" : "neg"}`;
  $("stat-closest").replaceChildren(
    ...(closest
      ? [
          h("span", { class: `risk ${riskClass(closest.risk)}` }, h("span", { class: "risk-chip" }, percent(closest.liq_distance_pct))),
          " ",
          h("span", { class: "dim stat-sub" }, closest.label),
        ]
      : ["—"]),
  );
  $("stat-actions").textContent = String(actions.length);
}

function placeholder(tag, text, colspan) {
  return h(tag, { class: "placeholder" }, colspan ? h("td", { colspan }, text) : text);
}

function render() {
  if (!state.dashboard) return;
  const wallets = visibleWallets();
  const actions = visibleActions();
  $("wallet-count").textContent = String(state.dashboard.wallets.length);
  $("wallet-rows").replaceChildren(...(wallets.length ? wallets.map(walletRow) : [placeholder("tr", "No wallets", 7)]));
  $("action-log").replaceChildren(
    ...(actions.length ? actions.map(logItem) : [placeholder("li", "No activity in the last 24 hours")]),
  );
  $("log-count").textContent = `${actions.length} events`;
  renderSummary(wallets, actions);
  renderStatus();
}

function renderStatus() {
  const feed = state.dashboard?.feed;
  const degraded = state.connection === "live" && feed && !feed.connected;
  const key = degraded ? "degraded" : state.connection;
  const source = feed ? ` · ${feed.mode}` : "";
  $("feed-status").className = `feed-status status-${key}`;
  $("feed-label").textContent = `${degraded ? "Degraded" : STATUS_TEXT[state.connection]}${source}`;
}

function renderFilter() {
  document.querySelectorAll("[data-filter]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.filter === state.filter));
  });
}

// --- wiring ---------------------------------------------------------------------------------

document.querySelectorAll("[data-filter]").forEach((button) => {
  button.addEventListener("click", () => {
    state.filter = button.dataset.filter;
    localStorage.setItem(FILTER_KEY, state.filter);
    renderFilter();
    render();
  });
});

renderFilter();
startAgoTicker();
connectDashboard(
  (dashboard) => {
    state.dashboard = dashboard;
    render();
  },
  (connection) => {
    state.connection = connection;
    renderStatus();
  },
);
