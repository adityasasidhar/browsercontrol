import { test } from "node:test";
import assert from "node:assert/strict";

import { backoffDelay, createConnection, makeProof } from "../addon/lib/connection.js";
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
    makeNonce: () => "ext-nonce-0123456789",
    setTimeoutImpl: (fn, ms) => { timers.push(ms); return timers.length; },
    clearTimeoutImpl: () => {},
  });
  return { conn, store, timers };
}

test("reconnect backoff doubles to 30 s", () => {
  const delays = Array.from({ length: 8 }, (_, attempt) => backoffDelay(attempt));
  assert.deepEqual(delays, [1000, 2000, 4000, 8000, 16000, 30000, 30000, 30000]);
});

// The same vectors are checked in tests/test_firefox_pairing.py.
const SERVER_PROOF = "C11zgKqoJddqD71bYtL2dNOtQFYQgqTw5ux2NsnAuEg";
const EXTENSION_PROOF = "k-fs0Lhwfc6NFNkOdH31T9Sze0IZ6eDjbZyVCYY2KIw";

async function handshake(ws) {
  ws.open();
  await ws.receive({ type: "challenge", nonce: "srv-nonce-0123456789", proof: SERVER_PROOF });
  await ws.receive({ type: "welcome" });
}

test("proofs match the server's HMAC", async () => {
  assert.equal(await makeProof("s3cret", "server", "ext-nonce-0123456789"), SERVER_PROOF);
  assert.equal(await makeProof("s3cret", "extension", "srv-nonce-0123456789"), EXTENSION_PROOF);
});

test("hello carries a nonce, never the secret", async () => {
  const { conn } = connection();
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  assert.equal(ws.url, "ws://127.0.0.1:9233/");
  ws.open();
  assert.deepEqual(ws.sent[0], { type: "hello", protocol: 1, nonce: "ext-nonce-0123456789" });
  assert.ok(!JSON.stringify(ws.sent).includes("s3cret"));
});

test("a server that proves the secret gets the extension's proof, then connects", async () => {
  const { conn } = connection();
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  await ws.receive({ type: "challenge", nonce: "srv-nonce-0123456789", proof: SERVER_PROOF });
  assert.deepEqual(ws.sent.at(-1), { type: "auth", proof: EXTENSION_PROOF });
  await ws.receive({ type: "welcome" });
  assert.equal(conn.state, "connected");
});

test("a server that can't prove the secret gets nothing and no retries", async () => {
  const { conn, store, timers } = connection({ shouldReconnect: () => true });
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  await ws.receive({ type: "challenge", nonce: "srv-nonce-0123456789", proof: "forged" });
  assert.equal(ws.sent.length, 1);
  assert.equal(ws.closed, true);
  assert.equal(conn.state, "needsPairing");
  assert.equal(conn.lastError, "unrecognised server");
  assert.equal(store.secret, "s3cret");
  assert.deepEqual(timers, []);
});

test("requests before the handshake finishes are ignored", async () => {
  let asked = 0;
  const { conn } = connection({ onRequest: async () => { asked++; return {}; } });
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  await ws.receive({ type: "request", id: 1, op: "capture", args: { tabId: 7 } });
  assert.equal(asked, 0);
});

test("pairing stores the secret from welcome", async () => {
  const { conn, store } = connection({ secret: null });
  await conn.connect("123456");
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  assert.deepEqual(ws.sent[0], { type: "hello", protocol: 1, nonce: "ext-nonce-0123456789", pairingCode: "123456" });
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
  await handshake(ws);
  await ws.receive({ type: "request", id: 4, op: "tabs.list", args: {} });
  await tick();
  assert.deepEqual(ws.sent.at(-1), { type: "response", id: 4, ok: true, result: { op: "tabs.list" } });
});

test("a dropped connection reconnects with backoff while tabs are shared", async () => {
  const { conn, timers } = connection({ shouldReconnect: () => true });
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  await handshake(ws);
  ws.drop();
  assert.equal(conn.state, "offline");
  assert.deepEqual(timers, [1000]);
});

test("disconnect does not reconnect", async () => {
  const { conn, timers } = connection({ shouldReconnect: () => true });
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  await handshake(ws);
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
  await handshake(ws);
  assert.equal(conn.send({ type: "event", event: "tabClosed", tabId: 1 }), true);
  assert.deepEqual(ws.sent.at(-1), { type: "event", event: "tabClosed", tabId: 1 });
});

test("a welcome without the server's proof is refused", async () => {
  let asked = 0;
  const { conn, store, timers } = connection({
    shouldReconnect: () => true,
    onRequest: async () => { asked++; return {}; },
  });
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  await ws.receive({ type: "welcome" });
  await ws.receive({ type: "request", id: 1, op: "tabs.list", args: {} });
  assert.equal(asked, 0);
  assert.equal(ws.closed, true);
  assert.equal(conn.state, "needsPairing");
  assert.equal(conn.lastError, "unrecognised server");
  assert.equal(store.secret, "s3cret");
  assert.deepEqual(timers, []);
});

test("only pairing can replace the stored secret", async () => {
  const { conn, store } = connection();
  await conn.connect();
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  await ws.receive({ type: "challenge", nonce: "srv-nonce-0123456789", proof: SERVER_PROOF });
  await ws.receive({ type: "welcome", secret: "other" });
  assert.equal(store.secret, "s3cret");
});

test("a pairing welcome without a secret is refused", async () => {
  const { conn, store } = connection({ secret: null });
  await conn.connect("123456");
  const ws = FakeWebSocket.instances.at(-1);
  ws.open();
  await ws.receive({ type: "welcome" });
  assert.equal(conn.state, "needsPairing");
  assert.equal(conn.lastError, "unrecognised server");
  assert.equal(ws.closed, true);
  assert.equal(store.secret, null);
});

test("only the latest of two quick connection attempts opens a socket", async () => {
  const { conn } = connection({ secret: null });
  const before = FakeWebSocket.instances.length;
  await Promise.all([conn.connect("111111"), conn.connect("222222")]);
  const opened = FakeWebSocket.instances.slice(before);
  assert.equal(opened.length, 1);
  opened[0].open();
  assert.equal(opened[0].sent[0].pairingCode, "222222");
});

test("disconnecting while a connection starts opens no socket", async () => {
  const { conn } = connection();
  const before = FakeWebSocket.instances.length;
  const pending = conn.connect();
  conn.disconnect();
  await pending;
  assert.equal(FakeWebSocket.instances.length, before);
  assert.equal(conn.state, "idle");
});
