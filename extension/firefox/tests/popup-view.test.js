import { test } from "node:test";
import assert from "node:assert/strict";

import { targetTab, view } from "../addon/lib/popup-view.js";

const base = {
  state: "connected", error: "", paired: true, shared: false, sharedCount: 0,
  hostPermission: true, port: 9233,
};
const tab = { id: 7, url: "https://example.com/", restricted: false };
const labels = (v) => v.buttons.map((b) => b.label);

test("not paired shows the code input", () => {
  const v = view({ ...base, state: "needsPairing", paired: false }, tab);
  assert.equal(v.showCodeInput, true);
  assert.equal(v.codeLabel, "Enter the pairing code shown by your agent");
  assert.ok(!labels(v).includes("Share this tab with BrowserControl"));
});

test("missing host permission shows only Allow access to websites", () => {
  const v = view({ ...base, hostPermission: false, paired: false }, tab);
  assert.deepEqual(labels(v), ["Allow access to websites"]);
  assert.equal(v.showCodeInput, false);
});

test("paired tab that is not shared offers Share this tab", () => {
  const v = view({ ...base, state: "idle" }, tab);
  assert.deepEqual(labels(v), ["Share this tab with BrowserControl"]);
  assert.equal(v.showCodeInput, false);
});

test("shared tab shows Stop sharing and Disconnect", () => {
  const v = view({ ...base, shared: true, sharedCount: 1 }, tab);
  assert.deepEqual(labels(v), ["Stop sharing", "Disconnect"]);
});

test("another shared tab keeps Disconnect next to Share", () => {
  const v = view({ ...base, sharedCount: 1 }, tab);
  assert.deepEqual(labels(v), ["Share this tab with BrowserControl", "Disconnect"]);
});

test("a restricted page cannot be shared", () => {
  const v = view({ ...base, state: "idle" }, { ...tab, url: "about:config", restricted: true });
  assert.deepEqual(labels(v), []);
  assert.match(v.message, /Firefox doesn't let extensions use this page/);
});

test("a wrong code says so and keeps the input", () => {
  const v = view({ ...base, state: "badCode", paired: false }, tab);
  assert.equal(v.showCodeInput, true);
  assert.match(v.message, /code didn't work/);
});

test("an unreachable server names the port", () => {
  const v = view({ ...base, state: "offline", shared: true, sharedCount: 1, port: 9300 }, tab);
  assert.match(v.message, /9300/);
});

test("the port setting is always offered", () => {
  assert.equal(view({ ...base, hostPermission: false }, tab).port, 9233);
});

test("tabUrl query targets the matching tab", () => {
  const tabs = [{ id: 1, url: "https://a/" }, { id: 2, url: "https://b/" }];
  assert.equal(targetTab("?tabUrl=https%3A%2F%2Fb%2F", tabs[0], tabs).id, 2);
});

test("tabId query targets that tab", () => {
  const tabs = [{ id: 1, url: "https://a/" }, { id: 2, url: "https://b/" }];
  assert.equal(targetTab("?tabId=2", tabs[0], tabs).id, 2);
});

test("without a query the active tab is the target", () => {
  const tabs = [{ id: 1, url: "https://a/" }];
  assert.equal(targetTab("", tabs[0], tabs).id, 1);
  assert.equal(targetTab("?tabUrl=https%3A%2F%2Fnope%2F", tabs[0], tabs), null);
});

test("a server that isn't the paired one asks for a new code", () => {
  const v = view({ ...base, state: "needsPairing", error: "unrecognised server", port: 9300 }, tab);
  assert.equal(v.showCodeInput, true);
  assert.match(v.message, /port 9300 isn't the BrowserControl this browser paired with/);
});
