// The waitFor op of the bridge protocol: wait_for's polling, done here so a wait costs
// the server one request. Each poll probes every frame of the agent tab for the text
// and the selector (actions.js waitProbe), and checks the tab's in-flight requests.

import { OpError } from "./dispatch.js";
import { NOT_SHARED } from "./page-call.js";
import { isRestricted } from "./restricted.js";

export const WAIT_STATES = ["visible", "hidden", "attached", "detached"];
const POLL_MS = 100;
// How shown a match is, from none to visible: the most shown frame wins.
const RANK = { detached: 0, hidden: 1, visible: 2 };

const defaultSleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Whether what the frames found ("visible", "hidden" or "detached") is the wanted state.
export function holds(found, state) {
  switch (state) {
    case "visible":
      return found === "visible";
    case "attached":
      return found !== "detached";
    case "hidden":
      return found !== "visible";
    case "detached":
      return found === "detached";
    default:
      return false;
  }
}

export function createWaitOps({ browserApi, pageCall, network, isShared, sleep = defaultSleep, now = () => Date.now() }) {
  // Checked on every poll, before and after reading the tab: once the user stops sharing
  // it, nothing about the tab (such as the page it moved to) reaches the agent.
  function checkShared(tabId) {
    if (!isShared(tabId)) throw new OpError("no_tab", NOT_SHARED);
  }

  // What every frame found, merged; null when the top frame could not be read (it is
  // mid-navigation), so a poll never mistakes a page in transit for one without matches.
  async function probe(tabId, args) {
    const merged = { text: "detached", selector: "detached" };
    let topRead = false;
    const all = await browserApi.webNavigation.getAllFrames({ tabId });
    for (const frame of (all ?? []).filter((f) => !f.errorOccurred)) {
      let result;
      try {
        result = await pageCall(tabId, frame.frameId, "__bcActions", "waitProbe", [args]);
      } catch (error) {
        if (error instanceof OpError) throw error;
        continue; // A frame the extension cannot enter, or one navigating away.
      }
      if (result?.__bcError) throw new OpError(result.__bcError.kind, result.__bcError.message);
      if (!result) continue;
      if (frame.frameId === 0) topRead = true;
      for (const key of ["text", "selector"]) {
        if (RANK[result[key]] > RANK[merged[key]]) merged[key] = result[key];
      }
    }
    return topRead ? merged : null;
  }

  return {
    // Wait until the text and/or the selector reach `state` and, with networkIdle, no
    // request has been in flight for quietMs. Answers {met, pending}: pending names
    // the conditions ("text", "selector", "network") still unmet at the timeout.
    async waitFor({ tabId, text = null, selector = null, state = "visible", networkIdle = false, quietMs = 500, timeoutMs = 10000 }) {
      if (!WAIT_STATES.includes(state)) throw new OpError("failed", `Unknown state: ${state}`);
      const args = {
        text: text === null || text === undefined ? null : String(text),
        selector: selector === null || selector === undefined ? null : String(selector),
      };
      const deadline = now() + Math.max(0, Number(timeoutMs) || 0);
      let quietSince = null;
      for (;;) {
        checkShared(tabId);
        const tab = await browserApi.tabs.get(tabId);
        checkShared(tabId);
        if (isRestricted(tab.url)) throw new OpError("restricted", tab.url ?? "");
        const pending = [];
        if (args.text !== null || args.selector !== null) {
          const found = await probe(tabId, args);
          for (const key of ["text", "selector"]) {
            if (args[key] !== null && (found === null || !holds(found[key], state))) pending.push(key);
          }
        }
        if (networkIdle) {
          if (network.busy(tabId)) {
            quietSince = null;
          } else {
            // Quiet since the later of this poll and the last request, so requests that
            // start and finish between polls still restart the window.
            quietSince = Math.max(quietSince ?? now(), network.lastActivity(tabId));
          }
          if (quietSince === null || now() - quietSince < quietMs) pending.push("network");
        }
        if (pending.length === 0) return { met: true, pending };
        if (now() >= deadline) return { met: false, pending };
        await sleep(POLL_MS);
      }
    },
  };
}
