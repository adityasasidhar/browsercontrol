// Minimal stand-ins for the WebExtension APIs the background modules use.

export function fakeBrowser(tabs = {}) {
  const badges = new Map();
  return {
    badges,
    action: {
      async setBadgeText({ tabId, text }) { badges.set(tabId, text); },
      async setBadgeBackgroundColor() {},
    },
    tabs: {
      async get(tabId) {
        if (!(tabId in tabs)) throw new Error(`Invalid tab ID: ${tabId}`);
        return { id: tabId, active: false, ...tabs[tabId] };
      },
    },
  };
}

export class FakeWebSocket {
  static instances = [];
  constructor(url) {
    this.url = url;
    this.sent = [];
    this.closed = false;
    FakeWebSocket.instances.push(this);
  }
  send(data) { this.sent.push(JSON.parse(data)); }
  close() { this.closed = true; this.onclose?.({ code: 1000 }); }
  // Test helpers.
  open() { this.onopen?.(); }
  receive(msg) { return this.onmessage?.({ data: JSON.stringify(msg) }); }
  drop(code = 1006) { this.onclose?.({ code }); }
}

export const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
