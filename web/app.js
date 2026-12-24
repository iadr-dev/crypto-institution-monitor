import { connectDashboard } from "./shared/api.js";
import { createCalculator } from "./shared/calculator.js";
import { agoElement, h, renderInto } from "./shared/dom.js";
import { NA, percent, pnlClass, riskClass, startAgoTicker, usd } from "./shared/format.js";
import { getLang, modeLabel, onLangChange, setLang, t, translateStatic, walletName } from "./shared/i18n.js";
import { leaderboardList, smartMoneyCard } from "./shared/smart.js";
import { consensusCard, logItem, notice, skeletonTiles, walletDetail, walletTile } from "./shared/views.js";

const FILTER_KEY = "whale-monitor.filter";
const SELECTED_KEY = "whale-monitor.selected";
const DETAIL_TAB_KEY = "whale-monitor.detail-tab";
const DETAIL_TABS = new Set(["overview", "calc", "board"]);

const state = {
  dashboard: null,
  filter: new URLSearchParams(location.search).get("filter") || localStorage.getItem(FILTER_KEY) || "all",
  selected: localStorage.getItem(SELECTED_KEY),
  detailTab: DETAIL_TABS.has(localStorage.getItem(DETAIL_TAB_KEY)) ? localStorage.getItem(DETAIL_TAB_KEY) : "overview",
  connection: "connecting",
  everConnected: false,
};

const $ = (id) => document.getElementById(id);
const list = (value) => (Array.isArray(value) ? value : []);
const byFilter = (items) => (state.filter === "btc" ? items.filter((i) => i.is_btc) : items);

const calculator = createCalculator({ withPicker: false });
$("calc-mount").append(calculator.element);

const expanded = new Set(); // "more" toggles opened in the smart-money card and leaderboard
const toggles = { open: expanded, onToggle: toggleMore };

function toggleMore(key) {
  if (!expanded.delete(key)) expanded.add(key);
  render();
}

function renderSmartMoney() {
  const smart = state.dashboard?.smart_money ?? null;
  renderInto($("smart"), smartMoneyCard(smart, toggles));
  renderInto($("board"), leaderboardList(smart, toggles));
}

function select(address) {
  if (state.detailTab === "board") showDetailTab("overview"); // picking a whale means: show me that whale
  state.selected = address;
  localStorage.setItem(SELECTED_KEY, address);
  render();
  if (!matchMedia("(min-width: 1024px)").matches)
    $("detail-pane").scrollIntoView({ behavior: "smooth", block: "start" });
}

/** Overview or calculator for the selected whale; the choice survives switching whales and reloads. */
function showDetailTab(tab) {
  state.detailTab = DETAIL_TABS.has(tab) ? tab : "overview";
  localStorage.setItem(DETAIL_TAB_KEY, state.detailTab);
  renderDetailTabs();
}

function renderDetailTabs() {
  document.querySelectorAll("[data-detail-tab]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.detailTab === state.detailTab));
  });
  $("detail").hidden = state.detailTab !== "overview";
  $("calc-mount").hidden = state.detailTab !== "calc";
  $("board").hidden = state.detailTab !== "board";
}

document.querySelectorAll("[data-detail-tab]").forEach((button) => {
  button.addEventListener("click", () => showDetailTab(button.dataset.detailTab));
});

/** "Size this trade" on the overview: select that whale and open the calculator tab. */
function sizeTrade(address) {
  state.selected = address;
  localStorage.setItem(SELECTED_KEY, address);
  showDetailTab("calc");
  render();
}

/** The selected wallet if it is visible, else the first visible one with a position. */
function selectedWallet(wallets) {
  return wallets.find((w) => w.address === state.selected) ?? wallets.find((w) => w.primary) ?? wallets[0] ?? null;
}

// --- rendering ------------------------------------------------------------------------------

function renderStats(wallets) {
  const notional = wallets.reduce(
    (sum, w) => sum + list(w.positions).reduce((s, p) => s + (p.notional_usd || 0), 0),
    0,
  );
  const pnl = wallets.reduce((sum, w) => sum + (w.unrealized_pnl || 0), 0);
  const closest = wallets.find((w) => w.liq_distance_pct != null);
  $("stat-notional").textContent = usd(notional);
  $("stat-pnl").textContent = usd(pnl, { signed: true });
  $("stat-pnl").className = `num ${pnlClass(pnl)}`;
  $("stat-closest").replaceChildren(
    ...(closest
      ? [
          h(
            "span",
            { class: `risk ${riskClass(closest.risk)}` },
            h("span", { class: "risk-chip" }, percent(closest.liq_distance_pct)),
          ),
          h("span", { class: "stat-sub" }, walletName(closest)),
        ]
      : [NA]),
  );
}

function renderBanner() {
  const banner = $("banner");
  if (state.connection !== "offline") return banner.replaceChildren();
  banner.replaceChildren(
    state.dashboard
      ? h(
          "div",
          { role: "alert" },
          agoElement("p", state.dashboard.generated_at_ms, "notice notice-error", "state.offline"),
        )
      : notice(t("state.unreachable"), "error"),
  );
}

function render() {
  translateStatic();
  renderLangButtons();
  renderStatus();
  renderBanner();
  renderSmartMoney();
  renderDetailTabs();
  if (!state.dashboard) {
    calculator.update([], null);
    $("wallet-count").textContent = t("app.walletCount", { n: NA });
    renderInto($("tiles"), skeletonTiles());
    renderInto($("detail"), notice(t("wallets.loading")));
    return;
  }
  const allWallets = list(state.dashboard.wallets);
  const wallets = byFilter(allWallets);
  const actions = byFilter(list(state.dashboard.actions));
  const current = selectedWallet(wallets);

  $("wallet-count").textContent = t("app.walletCount", {
    n: allWallets.length,
  });
  renderInto($("consensus"), consensusCard(state.dashboard.btc_consensus, state.dashboard.wallets));
  renderStats(wallets);
  renderInto(
    $("tiles"),
    wallets.length
      ? wallets.map((w) =>
          walletTile(w, {
            selected: w === current,
            onSelect: select,
            controls: "detail-pane",
          }),
        )
      : h("li", {}, notice(t("wallets.none"))),
  );
  renderInto($("detail"), current ? walletDetail(current, { onSize: sizeTrade }) : notice(t("detail.pick")));
  calculator.update(wallets, current?.address ?? null);

  renderInto($("action-log"), actions.length ? actions.map((a) => logItem(a, state.dashboard.wallets)) : h("li", {}, notice(t("log.none"))));
  $("log-count").textContent = t("log.count", { n: actions.length });
}

function renderStatus() {
  const feed = state.dashboard?.feed;
  const degraded = state.connection === "live" && feed && !feed.connected;
  const key = degraded ? "degraded" : state.connection;
  const mode = feed ? modeLabel(feed.mode) : "";
  $("feed-status").className = `feed-status status-${key}`;
  const status = t("status." + key);
  $("feed-label").textContent = mode ? `${status} · ${mode}` : status;
}

function renderFilter() {
  document
    .querySelectorAll("[data-filter]")
    .forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.filter === state.filter)));
}

function renderLangButtons() {
  document
    .querySelectorAll("[data-lang]")
    .forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === getLang())));
}

// --- wiring ---------------------------------------------------------------------------------

document.querySelectorAll("[data-filter]").forEach((button) =>
  button.addEventListener("click", () => {
    state.filter = button.dataset.filter;
    localStorage.setItem(FILTER_KEY, state.filter);
    renderFilter();
    render();
  }),
);
document
  .querySelectorAll("[data-lang]")
  .forEach((button) => button.addEventListener("click", () => setLang(button.dataset.lang)));
onLangChange(render);

renderFilter();
render();
startAgoTicker();
connectDashboard(
  (dashboard) => {
    state.dashboard = dashboard;
    render();
  },
  (connection) => {
    state.connection = connection;
    renderStatus();
    renderBanner();
  },
);
