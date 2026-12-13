// BrowserControl's Firefox extension: background event page.
//
// Holds the WebSocket to the BrowserControl server on this computer and the set of
// agent tabs (shared by the user, or opened from one), runs the server's requests
// in those tabs only, and reports tab changes back.
//
// Data collection declared in manifest.json (browser_specific_settings.gecko.
// data_collection_permissions), per Mozilla's taxonomy at
// https://extensionworkshop.com/documentation/develop/firefox-builtin-data-consent/ :
// - websiteContent: screenshots, text and HTML of the tabs the user shares go to the
//   BrowserControl server on this computer, which passes them to the user's AI agent.
// - browsingActivity: the URLs and titles of shared tabs go the same way.
// Nothing is sent anywhere else, and only tabs the user shares are read.

import { createAgentTabs } from "./lib/agent-tabs.js";
import { createConnection } from "./lib/connection.js";
import { handleRequest } from "./lib/dispatch.js";
import { createNetworkTracker } from "./lib/network.js";
import { createPageCall } from "./lib/page-call.js";
import { createPageOps } from "./lib/ops-page.js";
import { createTabOps } from "./lib/ops-tabs.js";
import { createWaitOps } from "./lib/ops-wait.js";
import { isRestricted } from "./lib/restricted.js";

const api = globalThis.browser;
const DEFAULT_PORT = 9233;
// An MV3 event page with an open WebSocket is suspended after ~30 s of no extension
// API calls (spike, Firefox 162); calling one every 20 s keeps it alive while needed.
const KEEPALIVE_MS = 20000;
const PAGE_SCRIPTS = ["content/page-scripts.js", "content/actions.js"];

async function getPort() {
  const { port } = await api.storage.local.get("port");
  const value = Number(port);
  return Number.isInteger(value) && value > 0 && value < 65536 ? value : DEFAULT_PORT;
}

async function getSecret() {
  const { secret } = await api.storage.local.get("secret");
  return typeof secret === "string" && secret ? secret : null;
}

async function setSecret(secret) {
  if (secret) await api.storage.local.set({ secret });
  else await api.storage.local.remove("secret");
}

const agentTabs = createAgentTabs(api, (event) => connection.send({ type: "event", ...event }));
const network = createNetworkTracker(api, (tabId) => agentTabs.has(tabId));
const pageCall = createPageCall(api, PAGE_SCRIPTS, (tabId) => agentTabs.has(tabId));
const ops = {
  ...createTabOps({ browserApi: api, agentTabs, pageCall, network }),
  ...createPageOps({ browserApi: api, pageCall }),
  ...createWaitOps({ browserApi: api, pageCall, network, isShared: (tabId) => agentTabs.has(tabId) }),
};
const tabUrl = async (tabId) => (await api.tabs.get(tabId)).url ?? "";

const connection = createConnection({
  getPort,
  getSecret,
  setSecret,
  onRequest: (msg) => handleRequest(msg, { ops, agentTabs, tabUrl }),
  onConnected: () => agentTabs.announce(),
  onStateChange: () => updateKeepalive(),
  shouldReconnect: () => agentTabs.size > 0,
});

let keepalive = null;
function updateKeepalive() {
  const wanted = agentTabs.size > 0 || ["connecting", "connected"].includes(connection.state);
  if (wanted && keepalive === null) {
    keepalive = setInterval(() => api.runtime.getPlatformInfo(), KEEPALIVE_MS);
  } else if (!wanted && keepalive !== null) {
    clearInterval(keepalive);
    keepalive = null;
  }
}

api.tabs.onRemoved.addListener((tabId) => {
  agentTabs.onRemoved(tabId);
  network.forget(tabId);
  updateKeepalive();
});
api.tabs.onCreated.addListener((tab) => agentTabs.onCreated(tab));
api.tabs.onUpdated.addListener((tabId, change) => {
  if (change.status) agentTabs.refreshBadge(tabId);
});

async function status(tabId) {
  return {
    state: connection.state,
    error: connection.lastError,
    paired: (await getSecret()) !== null,
    shared: Number.isInteger(tabId) && agentTabs.has(tabId),
    sharedCount: agentTabs.size,
    hostPermission: await api.permissions.contains({ origins: ["<all_urls>"] }),
    port: await getPort(),
  };
}

// Messages from the popup (runtime.sendMessage). Each answers with the new status.
async function onPopupMessage(msg) {
  const tabId = msg.tabId;
  switch (msg.cmd) {
    case "status":
      break;
    case "connect":
      if (agentTabs.size > 0 || (await getSecret())) await connection.connect();
      break;
    case "share": {
      if (!Number.isInteger(tabId)) throw new Error("There is no tab to share.");
      const { url } = await api.tabs.get(tabId);
      if (isRestricted(url)) throw new Error("Firefox doesn't let extensions use this page.");
      await agentTabs.share(tabId);
      updateKeepalive();
      await connection.connect();
      break;
    }
    case "pair":
      await connection.connect(String(msg.code ?? "").replace(/\D/g, ""));
      break;
    case "unshare":
      await agentTabs.unshare(tabId);
      updateKeepalive();
      break;
    case "disconnect": {
      const clearing = agentTabs.clear();
      connection.disconnect();
      await clearing;
      break;
    }
    case "setPort": {
      const port = Number(msg.port);
      if (!Number.isInteger(port) || port <= 0 || port >= 65536) throw new Error("Invalid port");
      await api.storage.local.set({ port });
      if (connection.state !== "idle") {
        connection.disconnect();
        await connection.connect();
      }
      break;
    }
    default:
      throw new Error(`Unknown command: ${msg.cmd}`);
  }
  updateKeepalive();
  return status(tabId);
}

api.runtime.onMessage.addListener((msg, sender) => {
  // Only the extension's own pages (the popup, also when opened as a tab) may drive it;
  // never a content script running in a web page.
  const ownPage = api.runtime.getURL("");
  if (sender.id !== api.runtime.id || !String(sender.url ?? "").startsWith(ownPage)) return undefined;
  return onPopupMessage(msg);
});
