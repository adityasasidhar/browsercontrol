import { test } from "node:test";
import assert from "node:assert/strict";

import { createNetworkTracker } from "../addon/lib/network.js";

function setup(tracked = () => true) {
  let clock = 0;
  const listeners = {};
  const event = (name) => ({ addListener: (fn) => { listeners[name] = fn; } });
  const browserApi = {
    webRequest: {
      onBeforeRequest: event("start"),
      onCompleted: event("done"),
      onErrorOccurred: event("error"),
    },
  };
  const network = createNetworkTracker(browserApi, tracked, () => clock);
  return { network, fire: (name, details) => listeners[name](details), at: (t) => { clock = t; } };
}

test("a request is busy until it completes, and its start and end are activity", () => {
  const { network, fire, at } = setup();
  assert.equal(network.lastActivity(7), 0);
  at(50);
  fire("start", { tabId: 7, requestId: "a", type: "xmlhttprequest" });
  assert.equal(network.busy(7), true);
  assert.equal(network.lastActivity(7), 50);
  at(90);
  fire("done", { tabId: 7, requestId: "a" });
  assert.equal(network.busy(7), false);
  assert.equal(network.lastActivity(7), 90);
});

test("ignored and untracked requests are not activity", () => {
  const { network, fire, at } = setup((tabId) => tabId === 7);
  at(50);
  fire("start", { tabId: 7, requestId: "ws", type: "websocket" });
  fire("start", { tabId: 8, requestId: "b", type: "xmlhttprequest" });
  at(90);
  fire("done", { tabId: 7, requestId: "ws" });
  fire("error", { tabId: 8, requestId: "b" });
  assert.equal(network.lastActivity(7), 0);
  assert.equal(network.lastActivity(8), 0);
  assert.equal(network.busy(7), false);
});

test("forget drops a tab's requests and activity", () => {
  const { network, fire, at } = setup();
  at(10);
  fire("start", { tabId: 7, requestId: "a", type: "script" });
  network.forget(7);
  assert.equal(network.busy(7), false);
  assert.equal(network.lastActivity(7), 0);
});
