// Turns a bridge request into a response: finds the op, enforces the agent tab set,
// and gives every failure one of the protocol's error kinds.

import { isHostPermissionError } from "./restricted.js";

export class OpError extends Error {
  constructor(kind, message) {
    super(message);
    this.kind = kind;
  }
}

export async function handleRequest(msg, { ops, agentTabs, tabUrl }) {
  const reply = (fields) => ({ type: "response", id: msg.id, ...fields });
  const op = Object.hasOwn(ops, msg.op) ? ops[msg.op] : null;
  if (!op) return reply({ ok: false, kind: "failed", error: `Unknown op: ${msg.op}` });
  const args = msg.args && typeof msg.args === "object" ? msg.args : {};
  if ("tabId" in args && !agentTabs.has(args.tabId)) {
    return reply({ ok: false, kind: "no_tab", error: `Tab ${args.tabId} is not shared with the agent.` });
  }
  try {
    const result = await op(args);
    return reply({ ok: true, result: result ?? {} });
  } catch (error) {
    if (error instanceof OpError) return reply({ ok: false, kind: error.kind, error: error.message });
    if (isHostPermissionError(error)) {
      const url = "tabId" in args ? await tabUrl(args.tabId).catch(() => "") : "";
      return reply({ ok: false, kind: "restricted", error: url });
    }
    if (/invalid tab id/i.test(String(error?.message))) {
      return reply({ ok: false, kind: "no_tab", error: String(error.message) });
    }
    return reply({ ok: false, kind: "failed", error: String(error?.message ?? error) });
  }
}
