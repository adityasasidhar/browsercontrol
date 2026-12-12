// Run one of the extension's own page functions in one frame of an agent tab.
//
// The page scripts (generated from BrowserControl's Python sources) are injected on
// demand, in the content-script world, and only into agent tabs. No code from the
// server ever runs: the server names an op, and the op names a function shipped here.
//
// Sharing is checked before every script, not only when a request arrives: an op that
// reads several frames stops as soon as the user stops sharing the tab.

import { OpError } from "./dispatch.js";

export const NOT_SHARED = "The tab is no longer shared with the agent.";

export function createPageCall(browserApi, files, isShared) {
  function checkShared(tabId) {
    if (!isShared(tabId)) throw new OpError("no_tab", NOT_SHARED);
  }

  async function run(tabId, frameId, namespace, name, args) {
    const [injection] = await browserApi.scripting.executeScript({
      target: { tabId, frameIds: [frameId] },
      func: (ns, fn, fnArgs) => {
        const lib = globalThis[ns];
        if (!lib) return { __bcMissing: true };
        return lib[fn](...fnArgs);
      },
      args: [namespace, name, args],
    });
    if (!injection) throw new Error(`Frame ${frameId} of tab ${tabId} is gone`);
    if (injection.error) throw injection.error instanceof Error ? injection.error : new Error(String(injection.error));
    return injection.result;
  }

  return async function pageCall(tabId, frameId, namespace, name, args = []) {
    checkShared(tabId);
    let result = await run(tabId, frameId, namespace, name, args);
    if (result && result.__bcMissing) {
      checkShared(tabId);
      await browserApi.scripting.executeScript({ target: { tabId, frameIds: [frameId] }, files });
      checkShared(tabId);
      result = await run(tabId, frameId, namespace, name, args);
      if (result && result.__bcMissing) throw new Error("The page scripts could not be loaded");
    }
    return result;
  };
}
