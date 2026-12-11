// The WebSocket to the BrowserControl server on this computer (the bridge).
//
// The extension connects out; the server never reaches in. The first connection
// pairs with the code the agent shows the user; later ones present the stored secret.

export const PROTOCOL_VERSION = 1;
const MAX_BACKOFF_MS = 30000;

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

  async function handleMessage(socket, data) {
    let msg;
    try {
      msg = JSON.parse(data);
    } catch {
      return;
    }
    if (socket !== ws || !msg || typeof msg !== "object") return;
    if (msg.type === "welcome") {
      if (typeof msg.secret === "string" && msg.secret) await setSecret(msg.secret);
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
    const secret = await getSecret();
    if (!pairingCode && !secret) {
      setState("needsPairing");
      return;
    }
    const port = await getPort();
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
    socket.onopen = () => {
      const hello = { type: "hello", protocol: PROTOCOL_VERSION };
      if (pairingCode) hello.pairingCode = pairingCode;
      else hello.secret = secret;
      socket.send(JSON.stringify(hello));
    };
    socket.onmessage = (event) => handleMessage(socket, event.data);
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
