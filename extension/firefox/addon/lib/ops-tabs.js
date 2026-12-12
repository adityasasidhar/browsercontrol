// Tab-level ops of the bridge protocol: tabs.*, navigate, history, capture, settle.

import { OpError } from "./dispatch.js";
import { NOT_SHARED } from "./page-call.js";
import { isRestricted } from "./restricted.js";

const NAV_START_MS = 1000;
const NAV_LOAD_MS = 20000;
const QUIET_MS = 200;
const POLL_MS = 50;
const NOTHING_SHARED = "No tab is shared with the agent.";

const defaultSleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export function createTabOps({ browserApi, agentTabs, pageCall, network, sleep = defaultSleep, now = () => Date.now() }) {
  async function openTab(tabId) {
    const tab = await browserApi.tabs.get(tabId);
    if (isRestricted(tab.url)) throw new OpError("restricted", tab.url ?? "");
    return tab;
  }

  // Run `trigger`, then wait for the top frame of tab `getTabId()` to reach
  // DOMContentLoaded (or a same-document navigation, or an error). Returns early when
  // no navigation starts at all, and at the latest after NAV_LOAD_MS.
  async function navigateAndWait(getTabId, trigger) {
    const nav = browserApi.webNavigation;
    const started = new Set();
    const finished = new Set();
    const record = (seen) => (details) => {
      if (details.frameId === 0) seen.add(details.tabId);
    };
    const onStart = record(started);
    const onDone = record(finished);
    const starts = [nav.onBeforeNavigate, nav.onCommitted];
    const ends = [
      nav.onDOMContentLoaded,
      nav.onErrorOccurred,
      nav.onHistoryStateUpdated,
      nav.onReferenceFragmentUpdated,
    ];
    starts.forEach((event) => event.addListener(onStart));
    ends.forEach((event) => event.addListener(onDone));
    try {
      await trigger();
      const begin = now();
      for (;;) {
        const tabId = getTabId();
        const waited = now() - begin;
        if (finished.has(tabId) || waited >= NAV_LOAD_MS) return;
        if (!started.has(tabId) && !finished.has(tabId) && waited >= NAV_START_MS) return;
        await sleep(POLL_MS);
      }
    } finally {
      starts.forEach((event) => event.removeListener(onStart));
      ends.forEach((event) => event.removeListener(onDone));
    }
  }

  async function urlOf(tabId) {
    return (await browserApi.tabs.get(tabId)).url ?? "";
  }

  return {
    async "tabs.list"() {
      const tabs = [];
      for (const tabId of agentTabs.list()) {
        try {
          const tab = await browserApi.tabs.get(tabId);
          tabs.push({ tabId, title: tab.title ?? "", url: tab.url ?? "", active: Boolean(tab.active) });
        } catch {
          // Closed meanwhile; onRemoved reports it.
        }
      }
      return { tabs };
    },

    // The agent opens tabs only while the user shares at least one: stopping sharing
    // everywhere ends its access, even with the connection still open.
    async "tabs.create"({ url }) {
      if (agentTabs.size === 0) throw new OpError("no_tab", NOTHING_SHARED);
      let tabId = null;
      const create = async () => {
        const tab = await browserApi.tabs.create({ url: url || "about:blank", active: true });
        tabId = tab.id;
        if (agentTabs.size === 0) {
          await browserApi.tabs.remove(tab.id).catch(() => {});
          throw new OpError("no_tab", NOTHING_SHARED);
        }
        await agentTabs.adopt(tab.id);
      };
      if (url) await navigateAndWait(() => tabId, create);
      else await create();
      return { tabId };
    },

    async "tabs.activate"({ tabId }) {
      await browserApi.tabs.update(tabId, { active: true });
      return {};
    },

    async "tabs.close"({ tabId }) {
      await browserApi.tabs.remove(tabId);
      return {};
    },

    async navigate({ tabId, url }) {
      await navigateAndWait(() => tabId, () => browserApi.tabs.update(tabId, { url }));
      return { url: await urlOf(tabId) };
    },

    async history({ tabId, kind }) {
      const actions = {
        back: () => browserApi.tabs.goBack(tabId),
        forward: () => browserApi.tabs.goForward(tabId),
        reload: () => browserApi.tabs.reload(tabId),
      };
      if (!actions[kind]) throw new OpError("failed", `Unknown history action: ${kind}`);
      await navigateAndWait(() => tabId, actions[kind]);
      return { url: await urlOf(tabId) };
    },

    async capture({ tabId }) {
      await openTab(tabId);
      const [injection] = await browserApi.scripting.executeScript({
        target: { tabId, frameIds: [0] },
        func: () => window.devicePixelRatio,
      });
      const ratio = Number(injection?.result) > 0 ? Number(injection.result) : 1;
      if (!agentTabs.has(tabId)) throw new OpError("no_tab", NOT_SHARED);
      // CSS pixels, like the element boxes and click(x=, y=).
      const dataUrl = await browserApi.tabs.captureTab(tabId, { format: "png", scale: 1 / ratio });
      return { png: dataUrl.slice(dataUrl.indexOf(",") + 1) };
    },

    async settle({ tabId, timeoutMs }) {
      await openTab(tabId);
      const deadline = now() + Math.max(0, Number(timeoutMs) || 0);
      let quietSince = null;
      let quiet = false;
      while (now() < deadline) {
        if (network.busy(tabId)) {
          quietSince = null;
        } else {
          quietSince ??= now();
          if (now() - quietSince >= QUIET_MS) {
            quiet = true;
            break;
          }
        }
        await sleep(POLL_MS);
      }
      const remaining = deadline - now();
      if (remaining > 50) {
        try {
          await pageCall(tabId, 0, "__bc", "domQuiet", [{ quiet: QUIET_MS, max: Math.min(remaining, 1000) }]);
        } catch {
          // A page that cannot run scripts has nothing to wait for.
        }
      }
      return { quiet };
    },
  };
}
