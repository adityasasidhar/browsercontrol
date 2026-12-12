// The tabs the agent may use: the ones the user shared, and the ones opened from them.

const BADGE = "BC";
const BADGE_COLOR = "#ef4444";

export function createAgentTabs(browserApi, emit) {
  const tabs = new Set();

  async function badge(tabId, on) {
    try {
      await browserApi.action.setBadgeText({ tabId, text: on ? BADGE : "" });
      if (on) await browserApi.action.setBadgeBackgroundColor({ tabId, color: BADGE_COLOR });
    } catch {
      // The tab closed meanwhile.
    }
  }

  async function describe(tabId) {
    try {
      const tab = await browserApi.tabs.get(tabId);
      return { title: tab.title ?? "", url: tab.url ?? "" };
    } catch {
      return { title: "", url: "" };
    }
  }

  return {
    async share(tabId) {
      tabs.add(tabId);
      await badge(tabId, true);
      emit({ event: "tabShared", tabId, ...(await describe(tabId)) });
    },
    // A tab the agent opened itself: the server already knows it.
    async adopt(tabId) {
      tabs.add(tabId);
      await badge(tabId, true);
    },
    async unshare(tabId) {
      if (!tabs.delete(tabId)) return;
      await badge(tabId, false);
      emit({ event: "tabUnshared", tabId });
    },
    // Disconnect: every tab leaves at once, before any await, so a tab opened from
    // one while the badges clear finds no agent tab to join.
    async clear() {
      const ids = [...tabs];
      tabs.clear();
      for (const tabId of ids) emit({ event: "tabUnshared", tabId });
      await Promise.all(ids.map((tabId) => badge(tabId, false)));
    },
    has(tabId) {
      return tabs.has(tabId);
    },
    list() {
      return [...tabs];
    },
    get size() {
      return tabs.size;
    },
    // Firefox resets per-tab badges when a page loads.
    async refreshBadge(tabId) {
      if (tabs.has(tabId)) await badge(tabId, true);
    },
    onRemoved(tabId) {
      if (tabs.delete(tabId)) emit({ event: "tabClosed", tabId });
    },
    async onCreated(tab) {
      if (tab.openerTabId === undefined || !tabs.has(tab.openerTabId) || tabs.has(tab.id)) return;
      tabs.add(tab.id);
      await badge(tab.id, true);
      emit({ event: "tabCreated", tabId: tab.id, openerTabId: tab.openerTabId, url: tab.url ?? "" });
    },
    // After (re)connecting, tell the server about every shared tab.
    async announce() {
      for (const tabId of tabs) emit({ event: "tabShared", tabId, ...(await describe(tabId)) });
    },
  };
}
