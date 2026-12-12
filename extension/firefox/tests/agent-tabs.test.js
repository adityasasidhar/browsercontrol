import { test } from "node:test";
import assert from "node:assert/strict";

import { createAgentTabs } from "../addon/lib/agent-tabs.js";
import { handleRequest, OpError } from "../addon/lib/dispatch.js";
import { fakeBrowser } from "./fakes.js";

function setup() {
  const api = fakeBrowser({
    7: { title: "Mail", url: "https://mail.example/" },
    8: { title: "Docs", url: "https://docs.example/" },
  });
  const events = [];
  const agentTabs = createAgentTabs(api, (event) => events.push(event));
  return { api, events, agentTabs };
}

const ops = {
  "tabs.list": async () => ({ tabs: [] }),
  capture: async () => ({ png: "AAAA" }),
  click: async () => { throw new OpError("stale", "it moved"); },
  collect: async () => { throw new Error("Missing host permission for the tab"); },
};

test("sharing a tab badges it and emits tabShared", async () => {
  const { api, events, agentTabs } = setup();
  await agentTabs.share(7);
  assert.equal(agentTabs.has(7), true);
  assert.equal(api.badges.get(7), "BC");
  assert.deepEqual(events, [{ event: "tabShared", tabId: 7, title: "Mail", url: "https://mail.example/" }]);
});

test("unsharing clears the badge and emits tabUnshared", async () => {
  const { api, events, agentTabs } = setup();
  await agentTabs.share(7);
  await agentTabs.unshare(7);
  assert.equal(agentTabs.has(7), false);
  assert.equal(api.badges.get(7), "");
  assert.deepEqual(events.at(-1), { event: "tabUnshared", tabId: 7 });
});

test("a tab opened from an agent tab joins and emits tabCreated", async () => {
  const { api, events, agentTabs } = setup();
  await agentTabs.share(7);
  await agentTabs.onCreated({ id: 9, openerTabId: 7, url: "https://popup.example/" });
  assert.equal(agentTabs.has(9), true);
  assert.equal(api.badges.get(9), "BC");
  assert.deepEqual(events.at(-1), {
    event: "tabCreated", tabId: 9, openerTabId: 7, url: "https://popup.example/",
  });
});

test("a tab opened from another tab is ignored", async () => {
  const { events, agentTabs } = setup();
  await agentTabs.share(7);
  await agentTabs.onCreated({ id: 9, openerTabId: 3, url: "https://x/" });
  assert.equal(agentTabs.has(9), false);
  assert.equal(events.length, 1);
});

test("closing an agent tab emits tabClosed", async () => {
  const { events, agentTabs } = setup();
  await agentTabs.share(7);
  agentTabs.onRemoved(7);
  assert.equal(agentTabs.has(7), false);
  assert.deepEqual(events.at(-1), { event: "tabClosed", tabId: 7 });
  agentTabs.onRemoved(5);
  assert.equal(events.length, 2);
});

test("announce re-emits every shared tab", async () => {
  const { events, agentTabs } = setup();
  await agentTabs.share(7);
  events.length = 0;
  await agentTabs.announce();
  assert.deepEqual(events, [{ event: "tabShared", tabId: 7, title: "Mail", url: "https://mail.example/" }]);
});

test("requests for tabs outside the agent set answer no_tab", async () => {
  const { agentTabs } = setup();
  const reply = await handleRequest(
    { type: "request", id: 1, op: "capture", args: { tabId: 7 } },
    { ops, agentTabs, tabUrl: async () => "" },
  );
  assert.equal(reply.ok, false);
  assert.equal(reply.kind, "no_tab");
  assert.equal(reply.id, 1);
});

test("requests for agent tabs run the op", async () => {
  const { agentTabs } = setup();
  await agentTabs.share(7);
  const reply = await handleRequest(
    { type: "request", id: 2, op: "capture", args: { tabId: 7 } },
    { ops, agentTabs, tabUrl: async () => "" },
  );
  assert.deepEqual(reply, { type: "response", id: 2, ok: true, result: { png: "AAAA" } });
});

test("unknown op answers failed", async () => {
  const { agentTabs } = setup();
  const reply = await handleRequest(
    { type: "request", id: 3, op: "nope", args: {} },
    { ops, agentTabs, tabUrl: async () => "" },
  );
  assert.equal(reply.kind, "failed");
  assert.equal(reply.error, "Unknown op: nope");
});

test("op errors keep their kind", async () => {
  const { agentTabs } = setup();
  await agentTabs.share(7);
  const reply = await handleRequest(
    { type: "request", id: 4, op: "click", args: { tabId: 7 } },
    { ops, agentTabs, tabUrl: async () => "" },
  );
  assert.deepEqual([reply.kind, reply.error], ["stale", "it moved"]);
});

test("missing host permission answers restricted with the page url", async () => {
  const { agentTabs } = setup();
  await agentTabs.share(7);
  const reply = await handleRequest(
    { type: "request", id: 5, op: "collect", args: { tabId: 7 } },
    { ops, agentTabs, tabUrl: async () => "https://addons.mozilla.org/x" },
  );
  assert.deepEqual([reply.kind, reply.error], ["restricted", "https://addons.mozilla.org/x"]);
});

test("clearing unshares every tab at once, so none opened meanwhile joins", async () => {
  const { api, events, agentTabs } = setup();
  await agentTabs.share(7);
  await agentTabs.share(8);
  events.length = 0;
  const clearing = agentTabs.clear();
  assert.equal(agentTabs.size, 0);
  await agentTabs.onCreated({ id: 9, openerTabId: 8 });
  await clearing;
  assert.equal(agentTabs.has(9), false);
  assert.deepEqual(events, [{ event: "tabUnshared", tabId: 7 }, { event: "tabUnshared", tabId: 8 }]);
  assert.equal(api.badges.get(7), "");
  assert.equal(api.badges.get(8), "");
});
