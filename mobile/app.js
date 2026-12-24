import { connectDashboard } from "/shared/api.js";
import {
  RISK_LABEL,
  actionSummary,
  ago,
  escapeHtml,
  explorerUrl,
  meterFill,
  percent,
  price,
  quantity,
  startAgoTicker,
  usd,
} from "/shared/format.js";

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

function card(wallet) {
  const p = wallet.primary;
  const side = wallet.side.toLowerCase();
  const pnlClass = wallet.unrealized_pnl > 0 ? "pos" : wallet.unrealized_pnl < 0 ? "neg" : "dim";
  const others = wallet.positions.slice(1);
  const action = wallet.last_action;

  const body = p
    ? `<div class="row">
         <span class="side side-${side}">${wallet.side}</span>
         <span class="num">${quantity(p.size, p.coin)}</span>
         <span class="dim num">${usd(p.notional_usd)}</span>
       </div>
       <div class="grid">
         <div><span class="k">uPnL</span><span class="num ${pnlClass}">${usd(wallet.unrealized_pnl, { signed: true })}</span></div>
         <div><span class="k">Liq price</span><span class="num">${price(p.liquidation_price)}</span></div>
         <div><span class="k">Mark</span><span class="num">${price(p.mark_price)}</span></div>
         <div><span class="k">Leverage</span><span class="num">${p.leverage}x</span></div>
       </div>
       ${others.length ? `<div class="more">+ ${others.map((o) => `${escapeHtml(o.coin)} ${o.side} ${usd(o.notional_usd)}`).join(", ")}</div>` : ""}`
    : `<div class="row"><span class="side side-flat">Flat</span><span class="dim">No open position</span></div>`;

  return `
    <li class="card risk risk-${wallet.risk}${wallet.is_btc ? " is-btc" : ""}">
      <div class="card-head">
        <a class="name" href="${explorerUrl(wallet.address)}" target="_blank" rel="noopener">
          ${escapeHtml(wallet.label)}${wallet.is_btc ? ' <span class="btc-badge">₿</span>' : ""}
        </a>
        <span class="risk-chip num">${wallet.liq_distance_pct != null ? percent(wallet.liq_distance_pct) : RISK_LABEL.none}</span>
      </div>
      ${wallet.liq_distance_pct != null ? `<div class="meter"><span style="width:${meterFill(wallet.liq_distance_pct)}%"></span></div>` : ""}
      ${body}
      <div class="foot">
        <span>${escapeHtml(actionSummary(action))}${action ? ` · <span data-ago="${action.time_ms}">${ago(action.time_ms)}</span>` : ""}</span>
        <span class="faint" data-ago="${wallet.updated_at_ms ?? ""}">${ago(wallet.updated_at_ms)}</span>
      </div>
    </li>`;
}

function logItem(action) {
  const subject = action.coin ? `${escapeHtml(action.coin)} ` : "";
  return `
    <li class="log-item${action.is_btc ? " is-btc" : ""}">
      <span class="kind kind-${action.kind.toLowerCase()}">${action.kind}</span>
      <div class="log-body">
        <div><strong>${escapeHtml(action.wallet_label)}</strong> ${subject}<span class="num">${usd(action.usd_value)}</span></div>
        <div class="faint" data-ago="${action.time_ms}">${ago(action.time_ms)}</div>
      </div>
    </li>`;
}

function render() {
  if (!state.dashboard) return;
  const wallets = byFilter(state.dashboard.wallets);
  const actions = byFilter(state.dashboard.actions);
  $("wallet-cards").innerHTML = wallets.map(card).join("") || `<li class="placeholder">No wallets</li>`;
  $("action-log").innerHTML = actions.map(logItem).join("") || `<li class="placeholder">No activity in the last 24 hours</li>`;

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
  document.querySelectorAll("[data-filter]").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.filter === state.filter)));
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
  navigator.serviceWorker.register("/m/sw.js", { scope: "/m/" }).catch(() => {});
}
