// In-flight requests per agent tab, for settle (like the server's network_quiet).

const IGNORED_TYPES = new Set(["websocket", "media"]);
// Requests open longer than this (long polling, streams) do not hold settle up.
const STALE_MS = 10000;

export function createNetworkTracker(browserApi, isTracked, now = () => Date.now()) {
  const inflight = new Map();
  // When a counted request last started or finished, per tab: a request that starts and
  // ends between two polls still restarts the quiet window.
  const lastActivity = new Map();
  const filter = { urls: ["<all_urls>"] };

  browserApi.webRequest.onBeforeRequest.addListener((details) => {
    if (details.tabId < 0 || IGNORED_TYPES.has(details.type) || !isTracked(details.tabId)) return;
    if (!inflight.has(details.tabId)) inflight.set(details.tabId, new Map());
    inflight.get(details.tabId).set(details.requestId, now());
    lastActivity.set(details.tabId, now());
  }, filter);
  const finished = (details) => {
    const requests = inflight.get(details.tabId);
    const started = requests?.get(details.requestId);
    if (started === undefined) return;
    requests.delete(details.requestId);
    // A stale request ending is not activity: it never held settle up while open.
    if (now() - started < STALE_MS) lastActivity.set(details.tabId, now());
  };
  browserApi.webRequest.onCompleted.addListener(finished, filter);
  browserApi.webRequest.onErrorOccurred.addListener(finished, filter);

  return {
    busy(tabId) {
      const requests = inflight.get(tabId);
      if (!requests) return false;
      const t = now();
      for (const started of requests.values()) if (t - started < STALE_MS) return true;
      return false;
    },
    // When a counted request last started or finished in the tab (0 if none has).
    lastActivity(tabId) {
      return lastActivity.get(tabId) ?? 0;
    },
    forget(tabId) {
      inflight.delete(tabId);
      lastActivity.delete(tabId);
    },
  };
}
