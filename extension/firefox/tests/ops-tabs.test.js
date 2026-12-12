import { test } from "node:test";
import assert from "node:assert/strict";

import { OpError } from "../addon/lib/dispatch.js";
import { createTabOps } from "../addon/lib/ops-tabs.js";

function event() {
  const listeners = new Set();
  return {
    addListener: (fn) => listeners.add(fn),
    removeListener: (fn) => listeners.delete(fn),
    fire: (details) => [...listeners].forEach((fn) => fn(details)),
    get count() { return listeners.size; },
  };
}

function setup({ url = "https://example.com/", ratio = 2, busyUntil = 0, shared = [7], onCreate = () => {} } = {}) {
  let clock = 0;
  const nav = {
    onBeforeNavigate: event(), onCommitted: event(), onDOMContentLoaded: event(),
    onErrorOccurred: event(), onHistoryStateUpdated: event(), onReferenceFragmentUpdated: event(),
  };
  const calls = [];
  const browserApi = {
    webNavigation: nav,
    tabs: {
      async get(tabId) { return { id: tabId, url, title: "T", active: true }; },
      async update(tabId, props) {
        calls.push(["update", tabId, props]);
        nav.onBeforeNavigate.fire({ tabId, frameId: 0 });
        setTimeout(() => nav.onDOMContentLoaded.fire({ tabId, frameId: 0 }), 0);
      },
      async create(props) { calls.push(["create", props]); onCreate(shared); return { id: 42 }; },
      async remove(tabId) { calls.push(["remove", tabId]); },
      async goBack(tabId) { calls.push(["goBack", tabId]); },
      async captureTab(tabId, options) { calls.push(["captureTab", tabId, options]); return "data:image/png;base64,iVBOR"; },
    },
    scripting: { async executeScript() { return [{ frameId: 0, result: ratio }]; } },
  };
  const pageCalls = [];
  const adopted = [];
  const ops = createTabOps({
    browserApi,
    agentTabs: {
      list: () => [...shared],
      has: (tabId) => shared.includes(tabId),
      get size() { return shared.length; },
      adopt: async (tabId) => { adopted.push(tabId); },
    },
    pageCall: async (...args) => { pageCalls.push(args); return true; },
    network: { busy: () => clock < busyUntil },
    sleep: async (ms) => { clock += ms; await new Promise((r) => setImmediate(r)); },
    now: () => clock,
  });
  return { ops, calls, nav, pageCalls, adopted, clock: () => clock };
}

test("navigate waits for the top frame and removes its listeners", async () => {
  const { ops, calls, nav } = setup();
  const result = await ops.navigate({ tabId: 7, url: "https://example.com/" });
  assert.deepEqual(result, { url: "https://example.com/" });
  assert.deepEqual(calls[0], ["update", 7, { url: "https://example.com/" }]);
  assert.equal(nav.onDOMContentLoaded.count, 0);
});

test("history returns soon when no navigation starts", async () => {
  const { ops, clock } = setup();
  await ops.history({ tabId: 7, kind: "back" });
  assert.ok(clock() >= 1000 && clock() < 2000, String(clock()));
});

test("capture strips the data url and scales to CSS pixels", async () => {
  const { ops, calls } = setup({ ratio: 2 });
  assert.deepEqual(await ops.capture({ tabId: 7 }), { png: "iVBOR" });
  assert.deepEqual(calls.at(-1), ["captureTab", 7, { format: "png", scale: 0.5 }]);
});

test("capture on a restricted page answers restricted", async () => {
  const { ops } = setup({ url: "about:config" });
  await assert.rejects(ops.capture({ tabId: 7 }), (e) => e instanceof OpError && e.kind === "restricted" && e.message === "about:config");
});

test("settle waits for the network, then for the DOM", async () => {
  const { ops, pageCalls, clock } = setup({ busyUntil: 600 });
  const result = await ops.settle({ tabId: 7, timeoutMs: 3000 });
  assert.equal(result.quiet, true);
  assert.ok(clock() >= 800, String(clock()));
  assert.equal(pageCalls[0][3], "domQuiet");
});

test("settle gives up at the timeout", async () => {
  const { ops, clock } = setup({ busyUntil: 1e9 });
  assert.deepEqual(await ops.settle({ tabId: 7, timeoutMs: 500 }), { quiet: false });
  assert.ok(clock() <= 600);
});

test("a new tab with a url waits for it to load", async () => {
  const { ops, calls, nav } = setup();
  const pending = ops["tabs.create"]({ url: "https://n/" });
  await new Promise((r) => setImmediate(r));
  nav.onDOMContentLoaded.fire({ tabId: 42, frameId: 0 });
  assert.deepEqual(await pending, { tabId: 42 });
  assert.deepEqual(calls[0], ["create", { url: "https://n/", active: true }]);
});

test("no new tab opens while no tab is shared", async () => {
  const { ops, calls } = setup({ shared: [] });
  await assert.rejects(ops["tabs.create"]({ url: "https://n/" }), (e) => e instanceof OpError && e.kind === "no_tab");
  assert.deepEqual(calls, []);
});

test("a tab that opens as sharing ends is closed, not adopted", async () => {
  const { ops, calls, adopted } = setup({ onCreate: (shared) => shared.splice(0) });
  await assert.rejects(ops["tabs.create"]({}), (e) => e instanceof OpError && e.kind === "no_tab");
  assert.deepEqual(adopted, []);
  assert.deepEqual(calls.at(-1), ["remove", 42]);
});

test("no screenshot of a tab that is no longer shared", async () => {
  const { ops, calls } = setup({ shared: [] });
  await assert.rejects(ops.capture({ tabId: 7 }), (e) => e instanceof OpError && e.kind === "no_tab");
  assert.equal(calls.some(([name]) => name === "captureTab"), false);
});
