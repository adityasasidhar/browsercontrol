// Page-level ops of the bridge protocol: collect, the element actions, scroll, read,
// html and find. Each runs the extension's own page functions (page-scripts.js and
// actions.js) in the frames of an agent tab.

import { OpError } from "./dispatch.js";
import { isRestricted } from "./restricted.js";

const FIND_ATTR = "data-bc-find";
// Nested frames to follow when a click point or the focus lies inside an iframe.
const MAX_DEPTH = 10;

// Map boxes from frame `frameId` into the top frame's viewport, as the server's
// elements._to_main_viewport does: each parent frame offsets them by its <iframe> and
// hit-tests them, and a box hidden by any ancestor stays hidden. `hit(parentId,
// childId, boxes)` runs frameHit in the parent; it answers null when the child's
// <iframe> is gone. Returns [{box, visible}] per box, or null when the chain broke.
export async function composeBoxes({ frameId, boxes, frames, hit }) {
  const parents = new Map(frames.map((f) => [f.frameId, f.parentFrameId]));
  let placed = boxes.map((box) => ({ box, visible: true }));
  let current = frameId;
  while (placed.some((p) => p.visible)) {
    const parent = parents.get(current);
    if (parent === undefined) return null;
    if (parent < 0) break;
    const hits = await hit(parent, current, placed.map((p) => p.box));
    if (!Array.isArray(hits) || hits.length !== placed.length) return null;
    placed = placed.map((p, i) => ({ box: hits[i].box, visible: p.visible && hits[i].visible }));
    current = parent;
  }
  return placed;
}

// Results of actions.js carry failures as data; turn them back into errors.
// A frame that can't be read is skipped, but a tab that stopped being shared ends the op.
function stopIfUnshared(error) {
  if (error instanceof OpError && error.kind === "no_tab") throw error;
}

function unwrap(result) {
  if (result && typeof result === "object" && result.__bcError) {
    throw new OpError(result.__bcError.kind, result.__bcError.message);
  }
  return result;
}

export function createPageOps({ browserApi, pageCall }) {
  async function checkTab(tabId) {
    const tab = await browserApi.tabs.get(tabId);
    if (isRestricted(tab.url)) throw new OpError("restricted", tab.url ?? "");
    return tab;
  }

  // A click on a link that opens a new tab: Firefox's popup blocker stops simulated
  // clicks from opening tabs, so actions.js cancels the attempt and the extension
  // opens the link itself, from the agent tab so the new tab joins the agent's tabs.
  async function openLinkTab(tabId, result) {
    if (!result?.openTab) return result;
    const { openTab: url, background, ...rest } = result;
    try {
      await browserApi.tabs.create({ url, openerTabId: tabId, active: !background });
    } catch (error) {
      throw new OpError("failed", `Firefox did not open the link (${url}): ${error?.message ?? error}`);
    }
    return { ...rest, mutations: Math.max(1, rest.mutations ?? 0) };
  }

  const act = async (tabId, frameId, name, args) =>
    unwrap(await pageCall(tabId, frameId, "__bcActions", name, args));

  // Run an action against a collected element, in the frame that holds it.
  async function onTarget(tabId, target, name, extra = []) {
    await checkTab(tabId);
    if (!target || typeof target.ref !== "string") throw new OpError("failed", "Missing target");
    try {
      return await act(tabId, target.frameId, name, [target, ...extra]);
    } catch (error) {
      if (error instanceof OpError) throw error;
      // The frame navigated away or was removed with the element in it.
      if (/frame/i.test(String(error?.message))) {
        throw new OpError("stale", "it is no longer on the page");
      }
      throw error;
    }
  }

  async function frames(tabId) {
    const all = await browserApi.webNavigation.getAllFrames({ tabId });
    return (all ?? []).filter((f) => !f.errorOccurred);
  }

  // Follow a point or the focus into nested frames: actions answer {descend} when
  // the target is an <iframe>.
  async function descend(tabId, name, args, next) {
    let frameId = 0;
    let current = args;
    for (let depth = 0; depth < MAX_DEPTH; depth++) {
      const result = await act(tabId, frameId, name, current);
      if (!result || result.descend === undefined) return result;
      frameId = result.descend;
      current = next(result, current);
    }
    throw new OpError("failed", "The frames on this page are nested too deeply.");
  }

  return {
    async collect({ tabId, generation }) {
      const tab = await checkTab(tabId);
      const all = await frames(tabId);
      const hit = async (parentId, childId, boxes) => {
        try {
          return await act(tabId, parentId, "frameHit", [childId, boxes]);
        } catch (error) {
          stopIfUnshared(error);
          return null;
        }
      };
      const elements = [];
      let doc = null;
      // Top frame first, so a page whose frames fail still reports its document.
      const ordered = [...all].sort((a, b) => (a.frameId === 0 ? -1 : b.frameId === 0 ? 1 : 0));
      for (const frame of ordered) {
        let result;
        try {
          result = await pageCall(tabId, frame.frameId, "__bc", "collect", [`g${generation}f${frame.frameId}`]);
        } catch (error) {
          stopIfUnshared(error);
          continue;
        }
        if (!result) continue;
        if (frame.frameId === 0) doc = result.doc ?? null;
        const raws = result.elements ?? [];
        if (raws.length === 0) continue;
        const placed = await composeBoxes({
          frameId: frame.frameId,
          boxes: raws.map((r) => [r.x, r.y, r.width, r.height]),
          frames: all,
          hit,
        });
        if (!placed) continue;
        raws.forEach((raw, i) => {
          if (placed[i].visible) {
            elements.push({ ...raw, frameId: frame.frameId, box: placed[i].box, doc: result.doc ?? null });
          }
        });
      }
      return { url: tab.url ?? "", doc, elements };
    },

    async verify({ tabId, target }) {
      await onTarget(tabId, target, "verify");
      return {};
    },

    async click({ tabId, target, button = "left", count = 1 }) {
      return openLinkTab(tabId, await onTarget(tabId, target, "click", [button, count]));
    },

    async clickAt({ tabId, x, y, button = "left", count = 1 }) {
      await checkTab(tabId);
      const result = await descend(tabId, "clickAt", [x, y, button, count], (r, args) => [r.x, r.y, ...args.slice(2)]);
      return openLinkTab(tabId, result);
    },

    async fill({ tabId, target, text }) {
      return onTarget(tabId, target, "fill", [String(text ?? "")]);
    },

    async press({ tabId, key }) {
      await checkTab(tabId);
      return descend(tabId, "press", [String(key)], (_r, args) => args);
    },

    async select({ tabId, target, option }) {
      return onTarget(tabId, target, "select", [String(option)]);
    },

    async check({ tabId, target, check }) {
      return onTarget(tabId, target, "check", [Boolean(check)]);
    },

    async scroll({ tabId, dx = 0, dy = 0, edge = null }) {
      await checkTab(tabId);
      await act(tabId, 0, "scroll", [{ dx, dy, edge }]);
      return {};
    },

    async scrollIntoView({ tabId, target }) {
      await onTarget(tabId, target, "scrollIntoView");
      return {};
    },

    async readText({ tabId, target }) {
      return onTarget(tabId, target, "readText");
    },

    async html({ tabId }) {
      await checkTab(tabId);
      return act(tabId, 0, "html", []);
    },

    async findAll({ tabId, query, role = "", limit = 20 }) {
      await checkTab(tabId);
      const matches = [];
      for (const frame of await frames(tabId)) {
        try {
          const found = await pageCall(tabId, frame.frameId, "__bc", "find", [
            { query: String(query ?? ""), role: String(role ?? ""), attr: FIND_ATTR, prefix: `f${frame.frameId}-`, limit },
          ]);
          for (const match of found ?? []) matches.push({ ...match, frameId: frame.frameId });
        } catch (error) {
          stopIfUnshared(error);
          // A frame the extension cannot enter.
        }
      }
      return { matches };
    },

    async findReveal({ tabId, frameId, tag, scroll = true }) {
      await checkTab(tabId);
      return act(tabId, frameId, "findReveal", [String(tag), scroll !== false]);
    },
  };
}
