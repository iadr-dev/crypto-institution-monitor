import { connectDashboard } from "../shared/api.js";
import { agoElement, h } from "../shared/dom.js";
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
  sideClass,
  startAgoTicker,
  usd,
} from "../shared/format.js";

const FILTER_KEY = "whale-monitor.filter";
const SEEN_KEY = "whale-monitor.seen-action";
const STATUS_TEXT = { live: "Live", polling: "Polling", offline: "Offline" };

const state = {
  dashboard: null,
  filter: localStorage.getItem(FILTER_KEY) || "all",
  view: "wallets",
  connection: "offline",
  seenActionMs: Number(localStorage.getItem(SEEN_KEY)) || 0,
};

const $ = (id) => document.getElementById(id);
const byFilter = (items) => (state.filter === "btc" ? items.filter((i) => i.is_btc) : items);

// --- rendering ------------------------------------------------------------------------------

function stat(label, value, className = "num") {
  return h("div", {}, h("span", { class: "k" }, label), h("span", { class: className }, value));
}

function cardBody(wallet, p) {
  if (!p) {
    return [h("div", { class: "row" }, h("span", { class: "side side-flat" }, "Flat"), h("span", { class: "dim" }, "No open position"))];
  }
  const others = wallet.positions.slice(1);
  return [
    h(
      "div",
      { class: "row" },
      h("span", { class: `side ${sideClass(wallet.side)}` }, wallet.side),
      h("span", { class: "num" }, quantity(p.size, p.coin)),
      h("span", { class: "dim num" }, usd(p.notional_usd)),
    ),
    h(
      "div",
      { class: "grid" },
      stat("uPnL", usd(wallet.unrealized_pnl, { signed: true }), `num ${pnlClass(wallet.unrealized_pnl)}`),
      stat("Liq price", price(p.liquidation_price)),
      stat("Mark", price(p.mark_price)),
      stat("Leverage", `${p.leverage}x`),
    ),
    others.length ? h("div", { class: "more" }, otherPositionsText(others)) : null,
  ];
}

function card(wallet) {
  const p = wallet.primary;
  const action = wallet.last_action;
  const hasLiq = wallet.liq_distance_pct != null;
  return h(
    "li",
    { class: `card risk ${riskClass(wallet.risk)}${wallet.is_btc ? " is-btc" : ""}` },
    h(
      "div",
      { class: "card-head" },
      h(
        "a",
        { class: "name", href: explorerUrl(wallet.address), target: "_blank", rel: "noopener" },
        wallet.label,
        wallet.is_btc ? [" ", h("span", { class: "btc-badge" }, "₿")] : null,
      ),
      h("span", { class: "risk-chip num" }, hasLiq ? percent(wallet.liq_distance_pct) : RISK_LABEL.none),
    ),
    hasLiq ? h("div", { class: "meter" }, h("span", { style: { width: `${meterFill(wallet.liq_distance_pct)}%` } })) : null,
    cardBody(wallet, p),
    h(
      "div",
      { class: "foot" },
      h("span", {}, actionSummary(action), action ? [" · ", agoElement("span", action.time_ms, "", ago)] : null),
      agoElement("span", wallet.updated_at_ms, "faint", ago),
    ),
  );
}

function logItem(action) {
  return h(
    "li",
    { class: `log-item${action.is_btc ? " is-btc" : ""}` },
    h("span", { class: `kind ${kindClass(action.kind)}` }, action.kind),
    h(
      "div",
      { class: "log-body" },
      h("div", {}, h("strong", {}, action.wallet_label), action.coin ? ` ${action.coin} ` : " ", h("span", { class: "num" }, usd(action.usd_value))),
      agoElement("div", action.time_ms, "faint", ago),
    ),
  );
}

function placeholder(text) {
  return h("li", { class: "placeholder" }, text);
}

function render() {
  if (!state.dashboard) return;
  const wallets = byFilter(state.dashboard.wallets);
  const actions = byFilter(state.dashboard.actions);
  $("wallet-cards").replaceChildren(...(wallets.length ? wallets.map(card) : [placeholder("No wallets")]));
  $("action-log").replaceChildren(...(actions.length ? actions.map(logItem) : [placeholder("No activity in the last 24 hours")]));

  const unseen = actions.filter((a) => a.time_ms > state.seenActionMs).length;
  const badge = $("activity-badge");
  badge.hidden = state.view === "activity" || unseen === 0;
  badge.textContent = unseen > 99 ? "99+" : String(unseen);
  if (state.view === "activity") markActivitySeen(actions);
  renderStatus();
}

function markActivitySeen(actions) {
  const newest = actions[0]?.time_ms ?? 0;
  if (newest > state.seenActionMs) {
    state.seenActionMs = newest;
    localStorage.setItem(SEEN_KEY, String(newest));
  }
}

function renderStatus() {
  const feed = state.dashboard?.feed;
  const degraded = state.connection === "live" && feed && !feed.connected;
  $("feed-status").className = `feed-status status-${degraded ? "degraded" : state.connection}`;
  $("feed-label").textContent = degraded ? "Degraded" : STATUS_TEXT[state.connection];
}

function renderChrome() {
  document.querySelectorAll("[data-filter]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.filter === state.filter)));
  document.querySelectorAll("[data-view]").forEach((b) => {
    if (b.dataset.view === state.view) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  $("view-wallets").hidden = state.view !== "wallets";
  $("view-activity").hidden = state.view !== "activity";
}

// --- wiring ---------------------------------------------------------------------------------

document.querySelectorAll("[data-filter]").forEach((button) =>
  button.addEventListener("click", () => {
    state.filter = button.dataset.filter;
    localStorage.setItem(FILTER_KEY, state.filter);
    renderChrome();
    render();
  }),
);

document.querySelectorAll("[data-view]").forEach((button) =>
  button.addEventListener("click", () => {
    state.view = button.dataset.view;
    renderChrome();
    render();
    window.scrollTo({ top: 0 });
  }),
);

renderChrome();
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

if ("serviceWorker" in navigator) {
  try {
    await navigator.serviceWorker.register("/m/sw.js", { scope: "/m/" });
  } catch {
    // Offline support is optional; the app works without it.
  }
}
