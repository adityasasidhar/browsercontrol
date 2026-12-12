// The toolbar popup: pair with the agent's code, share or stop sharing the tab,
// disconnect, and set the port. The background page does the work.

import { isRestricted } from "../lib/restricted.js";
import { targetTab, view } from "../lib/popup-view.js";

const api = globalThis.browser;
const $ = (id) => document.getElementById(id);
const POLL_MS = 250;
const POLL_LIMIT = 16;

let tab = null;

async function findTab() {
  const tabs = await api.tabs.query({});
  const [active] = await api.tabs.query({ active: true, currentWindow: true });
  const found = targetTab(location.search, active, tabs);
  return found ? { id: found.id, url: found.url ?? "", restricted: isRestricted(found.url) } : null;
}

function send(cmd, extra = {}) {
  return api.runtime.sendMessage({ cmd, tabId: tab?.id, ...extra });
}

function render(status) {
  const v = view(status, tab);
  $("title").textContent = v.title;
  $("message").textContent = v.message;
  $("message").dataset.tone = v.tone;
  $("pair-form").hidden = !v.showCodeInput;
  $("code-label").textContent = v.codeLabel;
  if (document.activeElement !== $("port")) $("port").value = String(v.port);
  const buttons = $("buttons");
  buttons.replaceChildren(
    ...v.buttons.map((b) => {
      const el = document.createElement("button");
      el.type = "button";
      el.id = `btn-${b.id}`;
      el.className = b.kind;
      el.textContent = b.label;
      el.addEventListener("click", () => onButton(b.id, el));
      return el;
    }),
  );
}

// Show a status, then follow it while it is still connecting.
async function update(statusPromise) {
  let status = await statusPromise;
  render(status);
  for (let i = 0; i < POLL_LIMIT && status.state === "connecting"; i++) {
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
    status = await send("status");
    render(status);
  }
}

function showError(error) {
  $("message").textContent = String(error?.message ?? error);
  $("message").dataset.tone = "error";
}

function onButton(id, el) {
  if (id === "allow") {
    // Must run inside the click, before any await, or Firefox refuses to ask.
    api.permissions
      .request({ origins: ["<all_urls>"] })
      .then(() => update(send("status")))
      .catch(showError);
    return;
  }
  if (id === "pair") {
    $("pair-form").requestSubmit();
    return;
  }
  el.disabled = true;
  update(send(id)).catch(showError);
}

$("pair-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const code = $("code").value.replace(/\D/g, "");
  if (code.length !== 6) {
    showError("The pairing code has 6 digits.");
    return;
  }
  update(send("pair", { code })).catch(showError);
});

$("port-form").addEventListener("submit", (event) => {
  event.preventDefault();
  update(send("setPort", { port: Number($("port").value) })).catch(showError);
});

findTab()
  .then((found) => {
    tab = found;
    return update(send("connect"));
  })
  .catch(showError);
