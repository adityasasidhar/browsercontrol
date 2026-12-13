import { test } from "node:test";
import assert from "node:assert/strict";

import { OpError } from "../addon/lib/dispatch.js";
import { createWaitOps, holds } from "../addon/lib/ops-wait.js";

const FRAMES = [{ frameId: 0, parentFrameId: -1 }, { frameId: 5, parentFrameId: 0 }];

// `probe(frameId, clock, args)` answers a frame's waitProbe, or throws.
function setup({ url = "https://example.com/", probe = () => ({ text: "detached", selector: "detached" }), busyUntil = 0 } = {}) {
  let clock = 0;
  const calls = [];
  const browserApi = {
    tabs: { async get(tabId) { return { id: tabId, url }; } },
    webNavigation: { async getAllFrames() { return FRAMES; } },
  };
  const pageCall = async (tabId, frameId, namespace, name, args) => {
    calls.push([tabId, frameId, namespace, name, args]);
    return probe(frameId, clock, args[0]);
  };
  const ops = createWaitOps({
    browserApi,
    pageCall,
    network: { busy: () => clock < busyUntil },
    sleep: async (ms) => { clock += ms; await new Promise((r) => setImmediate(r)); },
    now: () => clock,
  });
  return { ops, calls, clock: () => clock };
}

test("holds compares what the frames found with the wanted state", () => {
  assert.equal(holds("visible", "visible"), true);
  assert.equal(holds("hidden", "visible"), false);
  assert.equal(holds("hidden", "attached"), true);
  assert.equal(holds("detached", "attached"), false);
  assert.equal(holds("hidden", "hidden"), true);
  assert.equal(holds("detached", "hidden"), true);
  assert.equal(holds("visible", "hidden"), false);
  assert.equal(holds("detached", "detached"), true);
  assert.equal(holds("hidden", "detached"), false);
});

test("waits until the text shows up, probing every frame", async () => {
  const { ops, calls, clock } = setup({
    probe: (frameId, t) => ({ text: frameId === 5 && t >= 300 ? "visible" : "detached", selector: null }),
  });
  const result = await ops.waitFor({ tabId: 7, text: "Saved", state: "visible", timeoutMs: 5000 });
  assert.deepEqual(result, { met: true, pending: [] });
  assert.equal(clock(), 300);
  assert.deepEqual(calls[0], [7, 0, "__bcActions", "waitProbe", [{ text: "Saved", selector: null }]]);
  assert.deepEqual(new Set(calls.map((c) => c[1])), new Set([0, 5]));
});

test("gives up at the timeout and names what is still pending", async () => {
  const { ops, clock } = setup();
  const result = await ops.waitFor({ tabId: 7, text: "x", selector: "#y", state: "visible", timeoutMs: 500 });
  assert.deepEqual(result, { met: false, pending: ["text", "selector"] });
  assert.ok(clock() >= 500 && clock() <= 600, String(clock()));
});

test("a match shown in any frame is not hidden", async () => {
  const { ops } = setup({
    probe: (frameId) => ({ text: null, selector: frameId === 0 ? "hidden" : "visible" }),
  });
  const result = await ops.waitFor({ tabId: 7, selector: ".spinner", state: "hidden", timeoutMs: 200 });
  assert.deepEqual(result, { met: false, pending: ["selector"] });
});

test("attached and detached look at presence, not visibility", async () => {
  const { ops } = setup({ probe: () => ({ text: "hidden", selector: null }) });
  assert.equal((await ops.waitFor({ tabId: 7, text: "x", state: "attached", timeoutMs: 0 })).met, true);
  assert.equal((await ops.waitFor({ tabId: 7, text: "x", state: "detached", timeoutMs: 0 })).met, false);
});

test("a top frame in transit is not taken for a page without matches", async () => {
  const { ops, clock } = setup({
    probe: (frameId, t) => {
      if (frameId === 0 && t < 200) throw new Error("Frame not found");
      return { text: t < 200 ? "detached" : "visible", selector: null };
    },
  });
  // Detached would hold on the first poll if the unreadable top frame counted as empty.
  const result = await ops.waitFor({ tabId: 7, text: "Loading", state: "detached", timeoutMs: 1000 });
  assert.deepEqual(result, { met: false, pending: ["text"] });
  assert.ok(clock() >= 1000);
});

test("a frame the extension cannot enter is skipped", async () => {
  const { ops } = setup({
    probe: (frameId) => {
      if (frameId === 5) throw new Error("Missing host permission for the tab or frames");
      return { text: "visible", selector: null };
    },
  });
  assert.deepEqual(await ops.waitFor({ tabId: 7, text: "x", timeoutMs: 0 }), { met: true, pending: [] });
});

test("an invalid selector fails at once", async () => {
  const { ops, clock } = setup({
    probe: () => ({ __bcError: { kind: "failed", message: '"[" is not a valid CSS selector.' } }),
  });
  await assert.rejects(
    ops.waitFor({ tabId: 7, selector: "[", timeoutMs: 5000 }),
    (e) => e instanceof OpError && e.kind === "failed" && /not a valid CSS selector/.test(e.message),
  );
  assert.equal(clock(), 0);
});

test("the wait ends when the tab stops being shared", async () => {
  const { ops } = setup({
    probe: (frameId, t) => {
      if (t >= 200) throw new OpError("no_tab", "The tab is no longer shared with the agent.");
      return { text: "detached", selector: null };
    },
  });
  await assert.rejects(ops.waitFor({ tabId: 7, text: "x", timeoutMs: 5000 }), (e) => e instanceof OpError && e.kind === "no_tab");
});

test("a restricted page answers restricted", async () => {
  const { ops, calls } = setup({ url: "about:config" });
  await assert.rejects(
    ops.waitFor({ tabId: 7, text: "x", timeoutMs: 5000 }),
    (e) => e instanceof OpError && e.kind === "restricted" && e.message === "about:config",
  );
  assert.deepEqual(calls, []);
});

test("network idle waits for quietMs without a request in flight", async () => {
  const { ops, calls, clock } = setup({ busyUntil: 300 });
  const result = await ops.waitFor({ tabId: 7, networkIdle: true, quietMs: 500, timeoutMs: 5000 });
  assert.deepEqual(result, { met: true, pending: [] });
  assert.ok(clock() >= 800 && clock() <= 900, String(clock()));
  assert.deepEqual(calls, [], "no page probe without text or selector");
});

test("network idle that never comes is reported pending", async () => {
  const { ops } = setup({ busyUntil: 1e9, probe: () => ({ text: "visible", selector: null }) });
  const result = await ops.waitFor({ tabId: 7, text: "x", networkIdle: true, timeoutMs: 300 });
  assert.deepEqual(result, { met: false, pending: ["network"] });
});

test("an unknown state is refused", async () => {
  const { ops } = setup();
  await assert.rejects(ops.waitFor({ tabId: 7, text: "x", state: "gone" }), (e) => e instanceof OpError && e.kind === "failed");
});
