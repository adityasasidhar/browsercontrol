// The WebSocket to the BrowserControl server on this computer (the bridge).
//
// The extension connects out; the server never reaches in. The first connection
// pairs with the code the agent shows the user and receives a secret. On later ones
// each side proves it holds the secret with an HMAC of the other's nonce, and neither
// sends it: a program listening on the port in BrowserControl's place learns nothing
// and is refused.

export const PROTOCOL_VERSION = 1;
const MAX_BACKOFF_MS = 30000;
const PROOF_SERVER = "server";
const PROOF_EXTENSION = "extension";
export const UNRECOGNISED_SERVER = "unrecognised server";

function base64url(bytes) {
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function randomNonce() {
  return base64url(globalThis.crypto.getRandomValues(new Uint8Array(32)));
}

// HMAC-SHA256 of "label:nonce" keyed by the secret, base64url without padding
// (browsercontrol/firefox/pairing.py make_proof).
export async function makeProof(secret, label, nonce) {
  const encoder = new TextEncoder();
  const { subtle } = globalThis.crypto;
  const key = await subtle.importKey("raw", encoder.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const signature = await subtle.sign("HMAC", key, encoder.encode(`${label}:${nonce}`));
  return base64url(new Uint8Array(signature));
}

export function backoffDelay(attempt) {
  return Math.min(1000 * 2 ** attempt, MAX_BACKOFF_MS);
}

// States: idle, connecting, connected, offline (retrying while tabs are shared),
// needsPairing, badCode, busy (another extension is connected), refused.
export function createConnection({
  WebSocketImpl = globalThis.WebSocket,
  getPort,
  getSecret,
  setSecret,
  onRequest,
  onConnected = () => {},
  onStateChange = () => {},
  shouldReconnect = () => false,
  makeNonce = randomNonce,
  setTimeoutImpl = globalThis.setTimeout.bind(globalThis),
  clearTimeoutImpl = globalThis.clearTimeout.bind(globalThis),
}) {
  let ws = null;
  let welcomed = false;
  let state = "idle";
  let lastError = "";
  let attempt = 0;
  let timer = null;
  let stopped = false;
  // Bumped by every connect() and disconnect(): an attempt still awaiting storage
  // when a newer one starts, or the user disconnects, gives up instead of opening.
  let generation = 0;

  function setState(next, error = "") {
    state = next;
    lastError = error;
    onStateChange(next, error);
  }

  function cancelRetry() {
    if (timer !== null) clearTimeoutImpl(timer);
    timer = null;
  }

  function closeSocket() {
    const socket = ws;
    ws = null;
    welcomed = false;
    if (socket) {
      try {
        socket.close();
      } catch {
        // Already closed.
      }
    }
  }

  function scheduleRetry() {
    if (stopped || timer !== null) return;
    if (!["offline", "busy"].includes(state) || !shouldReconnect()) return;
    const delay = backoffDelay(attempt++);
    timer = setTimeoutImpl(() => {
      timer = null;
      connect();
    }, delay);
  }

  async function handleMessage(socket, handshake, data) {
    let msg;
    try {
      msg = JSON.parse(data);
    } catch {
      return;
    }
    if (socket !== ws || !msg || typeof msg !== "object") return;
    const unrecognised = () => {
      setState("needsPairing", UNRECOGNISED_SERVER);
      closeSocket();
    };
    if (msg.type === "challenge" && !welcomed && !handshake.pairing) {
      // The server must prove it holds our secret before it gets anything.
      const expected = await makeProof(handshake.secret, PROOF_SERVER, handshake.nonce);
      if (socket !== ws) return;
      if (msg.proof !== expected || typeof msg.nonce !== "string") {
        unrecognised();
        return;
      }
      handshake.proven = true;
      const proof = await makeProof(handshake.secret, PROOF_EXTENSION, msg.nonce);
      if (socket === ws) socket.send(JSON.stringify({ type: "auth", proof }));
    } else if (msg.type === "welcome" && !welcomed) {
      // Pairing: the welcome carries the new secret. Otherwise the server must have
      // proved the stored one first, and the stored secret stays.
      if (handshake.pairing) {
        if (typeof msg.secret !== "string" || !msg.secret) {
          unrecognised();
          return;
        }
        await setSecret(msg.secret);
        if (socket !== ws) return;
      } else if (!handshake.proven) {
        unrecognised();
        return;
      }
      welcomed = true;
      attempt = 0;
      setState("connected");
      onConnected();
    } else if (msg.type === "refused") {
      if (msg.reason === "unknown secret") {
        await setSecret(null);
        setState("needsPairing", msg.reason);
      } else if (msg.reason === "bad pairing code") {
        setState("badCode", msg.reason);
      } else if (msg.reason === "busy") {
        setState("busy", msg.reason);
      } else {
        setState("refused", String(msg.reason ?? ""));
      }
    } else if (msg.type === "request" && welcomed) {
      const response = await onRequest(msg);
      if (socket === ws && socket.readyState !== 3) socket.send(JSON.stringify(response));
    }
  }

  async function connect(pairingCode) {
    stopped = false;
    cancelRetry();
    if (!pairingCode && ws && (state === "connected" || state === "connecting")) return;
    closeSocket();
    const current = ++generation;
    const secret = await getSecret();
    if (current !== generation) return;
    if (!pairingCode && !secret) {
      setState("needsPairing");
      return;
    }
    const port = await getPort();
    if (current !== generation) return;
    setState("connecting");
    let socket;
    try {
      socket = new WebSocketImpl(`ws://127.0.0.1:${port}/`);
    } catch (error) {
      setState("offline", String(error?.message ?? error));
      scheduleRetry();
      return;
    }
    ws = socket;
    const handshake = { nonce: makeNonce(), secret, pairing: Boolean(pairingCode), proven: false };
    socket.onopen = () => {
      const hello = { type: "hello", protocol: PROTOCOL_VERSION, nonce: handshake.nonce };
      if (pairingCode) hello.pairingCode = pairingCode;
      socket.send(JSON.stringify(hello));
    };
    socket.onmessage = (event) => handleMessage(socket, handshake, event.data);
    socket.onerror = () => {};
    socket.onclose = () => {
      if (socket !== ws) return;
      ws = null;
      welcomed = false;
      if (state === "connected" || state === "connecting") setState("offline");
      scheduleRetry();
    };
  }

  function disconnect() {
    stopped = true;
    generation++;
    cancelRetry();
    closeSocket();
    attempt = 0;
    setState("idle");
  }

  function send(msg) {
    if (!ws || !welcomed) return false;
    ws.send(JSON.stringify(msg));
    return true;
  }

  return {
    connect,
    disconnect,
    send,
    get state() {
      return state;
    },
    get lastError() {
      return lastError;
    },
  };
}
