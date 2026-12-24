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
  shortAddress,
  startAgoTicker,
  usd,
} from "/shared/format.js";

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

function walletRow(wallet) {
  const p = wallet.primary;
  const side = wallet.side.toLowerCase();
  const others = wallet.positions.slice(1);
  const position = p
    ? `<div class="num">${quantity(p.size, p.coin)}</div>
       <div class="dim num">${usd(p.notional_usd)} · ${p.leverage}x</div>
       <div class="faint num small">entry ${price(p.entry_price)}</div>
       ${others.length ? `<div class="more">+ ${others.map((o) => `${escapeHtml(o.coin)} ${o.side} ${usd(o.notional_usd)}`).join(", ")}</div>` : ""}`
    : `<span class="dim">No open position</span>`;
  const pnlClass = wallet.unrealized_pnl > 0 ? "pos" : wallet.unrealized_pnl < 0 ? "neg" : "dim";
  const liq = p?.liquidation_price
    ? `<div class="risk-line"><span class="risk-chip num">${percent(wallet.liq_distance_pct)}</span>
         <span class="dim">${RISK_LABEL[wallet.risk]}</span></div>
       <div class="meter"><span style="width:${meterFill(wallet.liq_distance_pct)}%"></span></div>
       <div class="dim num small">liq ${price(p.liquidation_price)}</div>
       <div class="faint num small">mark ${price(p.mark_price)}</div>`
    : `<span class="dim">${p ? "No liquidation price" : "—"}</span>`;
  const action = wallet.last_action;

  return `
    <tr class="risk risk-${wallet.risk}${wallet.is_btc ? " is-btc" : ""}">
      <td data-label="Wallet">
        <div class="wallet-name">${escapeHtml(wallet.label)}${wallet.is_btc ? ' <span class="btc-badge">₿ BTC</span>' : ""}</div>
        <a class="faint num small" href="${explorerUrl(wallet.address)}" target="_blank" rel="noopener">${shortAddress(wallet.address)}</a>
      </td>
      <td data-label="Side"><span class="side side-${side}">${wallet.side}</span></td>
      <td data-label="Position">${position}</td>
      <td data-label="uPnL" class="right num ${pnlClass}">${p ? usd(wallet.unrealized_pnl, { signed: true }) : "—"}</td>
      <td data-label="Liq. distance" class="liq">${liq}</td>
      <td data-label="Last action">
        <div>${escapeHtml(actionSummary(action))}</div>
        ${action ? `<div class="faint small" data-ago="${action.time_ms}">${ago(action.time_ms)}</div>` : ""}
      </td>
      <td data-label="Updated" class="right faint small" data-ago="${wallet.updated_at_ms ?? ""}">${ago(wallet.updated_at_ms ?? "")}</td>
    </tr>`;
}

function logItem(action) {
  const kind = action.kind.toLowerCase();
  const subject = action.coin ? `${escapeHtml(action.coin)} ` : "";
  const size = action.size != null && action.coin ? ` · ${quantity(action.size, action.coin)}` : "";
  return `
    <li class="log-item${action.is_btc ? " is-btc" : ""}">
      <span class="kind kind-${kind}">${action.kind}</span>
      <div class="log-body">
        <div><strong>${escapeHtml(action.wallet_label)}</strong> ${subject}<span class="num">${usd(action.usd_value)}</span><span class="dim num">${size}</span></div>
        <div class="faint small" data-ago="${action.time_ms}">${ago(action.time_ms)}</div>
      </div>
    </li>`;
}

function renderSummary(wallets, actions) {
  const notional = wallets.reduce((sum, w) => sum + w.positions.reduce((s, p) => s + p.notional_usd, 0), 0);
  const pnl = wallets.reduce((sum, w) => sum + w.unrealized_pnl, 0);
  const closest = wallets.find((w) => w.liq_distance_pct != null);
  $("stat-notional").textContent = usd(notional);
  $("stat-pnl").textContent = usd(pnl, { signed: true });
  $("stat-pnl").className = `stat-value num ${pnl >= 0 ? "pos" : "neg"}`;
  $("stat-closest").innerHTML = closest
    ? `<span class="risk risk-${closest.risk}"><span class="risk-chip">${percent(closest.liq_distance_pct)}</span></span> <span class="dim stat-sub">${escapeHtml(closest.label)}</span>`
    : "—";
  $("stat-actions").textContent = String(actions.length);
}

function render() {
  if (!state.dashboard) return;
  const wallets = visibleWallets();
  const actions = visibleActions();
  $("wallet-count").textContent = String(state.dashboard.wallets.length);
  $("wallet-rows").innerHTML = wallets.map(walletRow).join("") || `<tr class="placeholder"><td colspan="7">No wallets</td></tr>`;
  $("action-log").innerHTML = actions.map(logItem).join("") || `<li class="placeholder">No activity in the last 24 hours</li>`;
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
    button.setAttribute("aria-checked", String(button.dataset.filter === state.filter));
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
