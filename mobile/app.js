import { connectDashboard } from "../shared/api.js";
import { createCalculator } from "../shared/calculator.js";
import { agoElement, h, renderInto } from "../shared/dom.js";
import { startAgoTicker } from "../shared/format.js";
import { getLang, modeLabel, onLangChange, setLang, t, translateStatic } from "../shared/i18n.js";
import { leaderboardList, smartMoneyCard } from "../shared/smart.js";
import { consensusCard, logItem, notice, skeletonTiles, walletDetail, walletTile } from "../shared/views.js";

const FILTER_KEY = "whale-monitor.filter";
const SEEN_KEY = "whale-monitor.seen-action";
const SELECTED_KEY = "whale-monitor.selected";
const VIEWS = new Set(["wallets", "activity", "board", "calc"]);

const state = {
  dashboard: null,
  filter: localStorage.getItem(FILTER_KEY) || "all",
  view: "wallets",
  expanded: null, // address of the whale card that is open
  selected: localStorage.getItem(SELECTED_KEY), // whale the calculator sizes against
  connection: "connecting",
  seenActionMs: Number(localStorage.getItem(SEEN_KEY)) || 0,
};

const $ = (id) => document.getElementById(id);
const list = (value) => (Array.isArray(value) ? value : []);
const byFilter = (items) => (state.filter === "btc" ? items.filter((i) => i.is_btc) : items);
const detailId = (address) => `detail-${String(address).replaceAll(/[^\w-]/g, "")}`;

const calculator = createCalculator({ withPicker: true, onPick: (address) => pick(address) });
$("view-calc").append(calculator.element);

const expanded = new Set(); // "more" toggles opened in the smart-money card and leaderboard
const toggles = { open: expanded, onToggle: toggleMore };

function toggleMore(key) {
  if (!expanded.delete(key)) expanded.add(key);
  render();
}

function renderSmartMoney() {
  const smart = state.dashboard?.smart_money ?? null;
  renderInto($("smart"), smartMoneyCard(smart, toggles));
  renderInto($("view-board"), leaderboardList(smart, toggles));
}

function pick(address) {
  state.selected = address;
  localStorage.setItem(SELECTED_KEY, address);
  render();
}

function toggle(address) {
  state.expanded = state.expanded === address ? null : address;
  render();
}

function sizeTrade(address) {
  pick(address);
  showView("calc");
}

// --- rendering ------------------------------------------------------------------------------

function walletItems(wallets) {
  if (!wallets.length) return [h("li", {}, notice(t("wallets.none")))];
  return wallets.flatMap((w) => {
    const open = w.address === state.expanded;
    const id = detailId(w.address);
    const tile = walletTile(w, { selected: open, onSelect: toggle, controls: id });
    return open ? [tile, h("li", { class: "card inline-detail" }, walletDetail(w, { id, onSize: sizeTrade }))] : [tile];
  });
}

function render() {
  translateStatic();
  renderChrome();
  renderBanner();
  renderSmartMoney();
  if (!state.dashboard) {
    renderInto($("tiles"), skeletonTiles());
    calculator.update([], null);
    return;
  }
  const wallets = byFilter(list(state.dashboard.wallets));
  const actions = byFilter(list(state.dashboard.actions));
  renderInto($("consensus"), consensusCard(state.dashboard.btc_consensus, state.dashboard.wallets));
  renderInto($("tiles"), walletItems(wallets));
  renderInto($("action-log"), actions.length ? actions.map((a) => logItem(a, state.dashboard.wallets)) : h("li", {}, notice(t("log.none"))));
  $("log-count").textContent = t("log.count", { n: actions.length });
  calculator.update(wallets, state.selected);

  const unseen = actions.filter((a) => a.time_ms > state.seenActionMs).length;
  const badge = $("activity-badge");
  badge.hidden = state.view === "activity" || unseen === 0;
  badge.textContent = unseen > 99 ? "99+" : String(unseen);
  if (state.view === "activity") markActivitySeen(actions);
}

function markActivitySeen(actions) {
  const newest = actions[0]?.time_ms ?? 0;
  if (newest > state.seenActionMs) {
    state.seenActionMs = newest;
    localStorage.setItem(SEEN_KEY, String(newest));
  }
}

function renderBanner() {
  if (state.connection !== "offline") return $("banner").replaceChildren();
  $("banner").replaceChildren(
    state.dashboard
      ? h(
          "div",
          { role: "alert" },
          agoElement("p", state.dashboard.generated_at_ms, "notice notice-error", "state.offline"),
        )
      : notice(t("state.unreachable"), "error"),
  );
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

function renderChrome() {
  const pressed = (selector, attr, value) =>
    document
      .querySelectorAll(selector)
      .forEach((b) => b.setAttribute("aria-pressed", String(b.dataset[attr] === value)));
  pressed("[data-filter]", "filter", state.filter);
  pressed("[data-lang]", "lang", getLang());
  document.querySelectorAll("[data-view]").forEach((b) => {
    if (b.dataset.view === state.view) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  VIEWS.forEach((view) => ($(`view-${view}`).hidden = state.view !== view));
  renderStatus();
}

function showView(view) {
  state.view = VIEWS.has(view) ? view : "wallets";
  render();
  window.scrollTo({ top: 0 });
}

// --- wiring ---------------------------------------------------------------------------------

document.querySelectorAll("[data-filter]").forEach((button) =>
  button.addEventListener("click", () => {
    state.filter = button.dataset.filter;
    localStorage.setItem(FILTER_KEY, state.filter);
    render();
  }),
);
document
  .querySelectorAll("[data-lang]")
  .forEach((button) => button.addEventListener("click", () => setLang(button.dataset.lang)));
document
  .querySelectorAll("[data-view]")
  .forEach((button) => button.addEventListener("click", () => showView(button.dataset.view)));
onLangChange(render);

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

if ("serviceWorker" in navigator) {
  try {
    await navigator.serviceWorker.register("/m/sw.js", { scope: "/m/" });
  } catch {
    // Offline support is optional; the app works without it.
  }
}
