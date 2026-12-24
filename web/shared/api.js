// Live dashboard data: server-sent events first, plain polling as a fallback.
// Used by both the web dashboard and the mobile PWA.

const STREAM_URL = "/api/stream";
const SNAPSHOT_URL = "/api/dashboard";
const POLL_INTERVAL_MS = 5000;
const FALLBACK_AFTER_MS = 8000;

/**
 * @param {(dashboard: object) => void} onData   called with every fresh dashboard payload
 * @param {(status: "live"|"polling"|"offline") => void} onStatus
 * @returns {() => void} stop function
 */
export function connectDashboard(onData, onStatus) {
  let source = null;
  let pollTimer = null;
  let fallbackTimer = null;
  let stopped = false;

  const fetchOnce = async () => {
    try {
      const response = await fetch(SNAPSHOT_URL, { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      onData(await response.json());
      return true;
    } catch {
      return false;
    }
  };

  const startPolling = () => {
    if (pollTimer || stopped) return;
    const tick = async () => onStatus((await fetchOnce()) ? "polling" : "offline");
    void tick();
    pollTimer = setInterval(tick, POLL_INTERVAL_MS);
  };

  const stopPolling = () => {
    clearInterval(pollTimer);
    pollTimer = null;
  };

  const openStream = () => {
    source = new EventSource(STREAM_URL);
    // EventSource reconnects on its own; we only add polling while it is down.
    source.addEventListener("dashboard", (event) => {
      clearTimeout(fallbackTimer);
      fallbackTimer = null;
      stopPolling();
      onStatus("live");
      onData(JSON.parse(event.data));
    });
    source.addEventListener("error", () => {
      if (!fallbackTimer && !pollTimer) fallbackTimer = setTimeout(startPolling, FALLBACK_AFTER_MS);
    });
  };

  void fetchOnce(); // fast first paint, before the stream handshake completes
  if ("EventSource" in window) openStream();
  else startPolling();

  // Phones suspend background tabs; refresh immediately when the user comes back.
  const onVisible = () => {
    if (document.visibilityState === "visible") void fetchOnce();
  };
  document.addEventListener("visibilitychange", onVisible);

  return () => {
    stopped = true;
    source?.close();
    stopPolling();
    clearTimeout(fallbackTimer);
    document.removeEventListener("visibilitychange", onVisible);
  };
}
