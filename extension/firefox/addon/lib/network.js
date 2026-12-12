// In-flight requests per agent tab, for settle (like the server's network_quiet).

const IGNORED_TYPES = new Set(["websocket", "media"]);
// Requests open longer than this (long polling, streams) do not hold settle up.
const STALE_MS = 10000;

export function createNetworkTracker(browserApi, isTracked, now = () => Date.now()) {
  const inflight = new Map();
  const filter = { urls: ["<all_urls>"] };

  browserApi.webRequest.onBeforeRequest.addListener((details) => {
    if (details.tabId < 0 || IGNORED_TYPES.has(details.type) || !isTracked(details.tabId)) return;
    if (!inflight.has(details.tabId)) inflight.set(details.tabId, new Map());
    inflight.get(details.tabId).set(details.requestId, now());
  }, filter);
  const finished = (details) => inflight.get(details.tabId)?.delete(details.requestId);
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
    forget(tabId) {
      inflight.delete(tabId);
    },
  };
}
