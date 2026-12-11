import { test } from "node:test";
import assert from "node:assert/strict";

import { backoffDelay, createConnection } from "../addon/lib/connection.js";
import { FakeWebSocket, tick } from "./fakes.js";

function connection({ secret = "s3cret", shouldReconnect = () => false, onRequest } = {}) {
  const store = { secret };
  const timers = [];
  const conn = createConnection({
    WebSocketImpl: FakeWebSocket,
    getPort: async () => 9233,
    getSecret: async () => store.secret,
    setSecret: async (value) => { store.secret = value; },
    onRequest: onRequest ?? (async (msg) => ({ type: "response", id: msg.id, ok: true, result: {} })),
    shouldReconnect,
    setTimeoutImpl: (fn, ms) => { timers.push(ms); return timers.length; },
    clearTimeoutImpl: () => {},
  });
  return { conn, store, timers };
}

test("reconnect backoff doubles to 30 s", () => {
  const delays = Array.from({ length: 8 }, (_, attempt) => backoffDelay(attempt));
  assert.deepEqual(delays, [1000, 2000, 4000, 8000, 16000, 30000, 30000, 30000]);
});

test("hello carries the stored secret and welcome connects", async () => {
  FakeWebSocket.instances = [];
  const { conn } = connection();
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  assert.equal(ws.url, "ws://127.0.0.1:9233/");
  ws.open();
  assert.deepEqual(ws.sent[0], { type: "hello", protocol: 1, secret: "s3cret" });
  await ws.receive({ type: "welcome" });
  assert.equal(conn.state, "connected");
});

test("pairing stores the secret from welcome", async () => {
  const { conn, store } = connection({ secret: null });
  await conn.connect("123456");
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  assert.deepEqual(ws.sent[0], { type: "hello", protocol: 1, pairingCode: "123456" });
  await ws.receive({ type: "welcome", secret: "new-secret" });
  assert.equal(store.secret, "new-secret");
  assert.equal(conn.state, "connected");
});

test("without a secret or code it needs pairing and opens nothing", async () => {
  FakeWebSocket.instances = [];
  const { conn } = connection({ secret: null });
  await conn.connect();
  assert.equal(conn.state, "needsPairing");
  assert.equal(FakeWebSocket.instances.length, 0);
});

test("refused unknown secret clears the stored secret", async () => {
  const { conn, store } = connection();
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  await ws.receive({ type: "refused", reason: "unknown secret" });
  ws.drop(4401);
  assert.equal(store.secret, null);
  assert.equal(conn.state, "needsPairing");
});

test("requests are answered through onRequest", async () => {
  const { conn } = connection({
    onRequest: async (msg) => ({ type: "response", id: msg.id, ok: true, result: { op: msg.op } }),
  });
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  await ws.receive({ type: "welcome" });
  await ws.receive({ type: "request", id: 4, op: "tabs.list", args: {} });
  await tick();
  assert.deepEqual(ws.sent.at(-1), { type: "response", id: 4, ok: true, result: { op: "tabs.list" } });
});

test("a dropped connection reconnects with backoff while tabs are shared", async () => {
  const { conn, timers } = connection({ shouldReconnect: () => true });
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  await ws.receive({ type: "welcome" });
  ws.drop();
  assert.equal(conn.state, "offline");
  assert.deepEqual(timers, [1000]);
});

test("disconnect does not reconnect", async () => {
  const { conn, timers } = connection({ shouldReconnect: () => true });
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  await ws.receive({ type: "welcome" });
  conn.disconnect();
  assert.equal(ws.closed, true);
  assert.equal(conn.state, "idle");
  assert.deepEqual(timers, []);
});

test("events are sent only while connected", async () => {
  const { conn } = connection();
  assert.equal(conn.send({ type: "event", event: "tabClosed", tabId: 1 }), false);
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  await ws.receive({ type: "welcome" });
  assert.equal(conn.send({ type: "event", event: "tabClosed", tabId: 1 }), true);
  assert.deepEqual(ws.sent.at(-1), { type: "event", event: "tabClosed", tabId: 1 });
});
