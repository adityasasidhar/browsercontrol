import { test } from "node:test";
import assert from "node:assert/strict";

import { OpError } from "../addon/lib/dispatch.js";
import { createPageOps } from "../addon/lib/ops-page.js";

const TARGET = { frameId: 0, ref: "g1f0-3", fp: null, local: [0, 0, 10, 10] };

function setup(actionResult) {
  const created = [];
  const browserApi = {
    tabs: {
      async get(tabId) { return { id: tabId, url: "https://example.com/" }; },
      async create(props) {
        created.push(props);
        if (props.url.startsWith("about:")) throw new Error("Illegal URL: about:config");
        return { id: 99 };
      },
    },
  };
  const ops = createPageOps({ browserApi, pageCall: async () => actionResult });
  return { ops, created };
}

test("a click on a new-tab link opens it from the agent tab", async () => {
  const { ops, created } = setup({ mutations: 0, urlChanged: false, openTab: "https://x/other" });
  const result = await ops.click({ tabId: 7, target: TARGET, button: "left", count: 1 });
  assert.deepEqual(created, [{ url: "https://x/other", openerTabId: 7, active: true }]);
  assert.deepEqual(result, { mutations: 1, urlChanged: false });
});

test("a middle click opens the link in a background tab", async () => {
  const { ops, created } = setup({ mutations: 0, urlChanged: false, openTab: "https://x/", background: true });
  await ops.click({ tabId: 7, target: TARGET, button: "middle", count: 1 });
  assert.equal(created[0].active, false);
});

test("a plain click opens nothing", async () => {
  const { ops, created } = setup({ mutations: 2, urlChanged: true });
  assert.deepEqual(await ops.click({ tabId: 7, target: TARGET }), { mutations: 2, urlChanged: true });
  assert.deepEqual(created, []);
});

test("a link Firefox will not open answers failed", async () => {
  const { ops } = setup({ mutations: 0, urlChanged: false, openTab: "about:config" });
  await assert.rejects(
    ops.click({ tabId: 7, target: TARGET }),
    (e) => e instanceof OpError && e.kind === "failed" && /did not open the link/.test(e.message),
  );
});

test("a scan stops when the tab stops being shared partway", async () => {
  const browserApi = {
    tabs: { async get(tabId) { return { id: tabId, url: "https://example.com/" }; } },
    webNavigation: {
      async getAllFrames() {
        return [{ frameId: 0, parentFrameId: -1 }, { frameId: 5, parentFrameId: 0 }];
      },
    },
  };
  const read = [];
  const pageCall = async (tabId, frameId) => {
    if (frameId !== 0) throw new OpError("no_tab", "The tab is no longer shared with the agent.");
    read.push(frameId);
    return { doc: "d", elements: [] };
  };
  const ops = createPageOps({ browserApi, pageCall });
  await assert.rejects(ops.collect({ tabId: 7, generation: 1 }), (e) => e instanceof OpError && e.kind === "no_tab");
  await assert.rejects(ops.findAll({ tabId: 7, query: "x" }), (e) => e instanceof OpError && e.kind === "no_tab");
});
