// What the popup shows for a connection status and a tab. Pure, so it is tested in Node.

export const COPY = {
  share: "Share this tab with BrowserControl",
  unshare: "Stop sharing",
  codeLabel: "Enter the pairing code shown by your agent",
  allow: "Allow access to websites",
  disconnect: "Disconnect",
  pair: "Pair",
  port: "Port",
};

const button = (id, kind = "secondary") => ({ id, label: COPY[id], kind });

function connectionMessage(status) {
  switch (status.state) {
    case "connected":
      return "Connected to BrowserControl.";
    case "connecting":
      return "Connecting to BrowserControl…";
    case "offline":
      return `Can't reach BrowserControl on port ${status.port}. Ask your agent to connect to Firefox; this retries while a tab is shared.`;
    case "busy":
      return "Another browser is already connected to BrowserControl.";
    case "refused":
      return `BrowserControl refused the connection: ${status.error || "unknown reason"}.`;
    default:
      return "";
  }
}

// status: from the background page ({state, error, paired, shared, sharedCount,
// hostPermission, port}); tab: {id, url, restricted} or null.
export function view(status, tab) {
  const base = {
    title: "BrowserControl",
    message: "",
    tone: "info",
    buttons: [],
    showCodeInput: false,
    codeLabel: COPY.codeLabel,
    port: status.port,
  };

  if (!status.hostPermission) {
    return {
      ...base,
      message: "Firefox asks before an extension may read websites. BrowserControl only reads the tabs you share.",
      buttons: [button("allow", "primary")],
    };
  }

  const linked = status.sharedCount > 0 || ["connected", "connecting", "offline", "busy"].includes(status.state);
  const disconnect = linked ? [button("disconnect")] : [];

  if (!status.paired || status.state === "needsPairing" || status.state === "badCode") {
    let message = "Ask your agent to connect to Firefox. It shows a code to enter here.";
    let tone = "info";
    if (status.state === "badCode") {
      message = "That code didn't work. Codes last 2 minutes; ask your agent for a new one.";
      tone = "error";
    } else if (status.error === "unrecognised server") {
      message = `The program on port ${status.port} isn't the BrowserControl this browser paired with. Ask your agent to connect to Firefox for a new code.`;
      tone = "error";
    } else if (status.error === "unknown secret") {
      message = "BrowserControl no longer knows this browser. Ask your agent to connect again for a new code.";
      tone = "error";
    } else if (status.state === "offline") {
      message = connectionMessage(status);
      tone = "error";
    }
    return { ...base, message, tone, showCodeInput: true, buttons: [button("pair", "primary")] };
  }

  if (tab?.restricted) {
    return {
      ...base,
      message: "Firefox doesn't let extensions use this page (about: pages, addons.mozilla.org, the PDF viewer and view-source).",
      tone: "warning",
      buttons: disconnect,
    };
  }

  const tone = ["offline", "busy", "refused"].includes(status.state) ? "error" : "info";
  if (status.shared) {
    const message = status.state === "connected"
      ? "The agent can see and use this tab, and tabs opened from it."
      : connectionMessage(status);
    return {
      ...base,
      title: "Shared with BrowserControl",
      message,
      tone,
      buttons: [button("unshare"), button("disconnect")],
    };
  }

  return {
    ...base,
    message: status.sharedCount > 0 ? connectionMessage(status) : "The agent can only use tabs you share.",
    tone: status.sharedCount > 0 ? tone : "info",
    buttons: [button("share", "primary"), ...disconnect],
  };
}

// The tab the popup acts on: ?tabId= or ?tabUrl= (the popup opened as a page, as the
// test harness does), else the active tab. Null when the query matches no tab.
export function targetTab(search, activeTab, tabs) {
  const params = new URLSearchParams(search);
  if (params.has("tabId")) {
    const id = Number(params.get("tabId"));
    return tabs.find((t) => t.id === id) ?? null;
  }
  if (params.has("tabUrl")) {
    const url = params.get("tabUrl");
    return tabs.find((t) => t.url === url) ?? null;
  }
  return activeTab ?? null;
}
