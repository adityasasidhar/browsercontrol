import { test } from "node:test";
import assert from "node:assert/strict";

import { OpError } from "../addon/lib/dispatch.js";
import { createPageCall } from "../addon/lib/page-call.js";

function setup(shared) {
  const runs = [];
  const browserApi = {
    scripting: {
      async executeScript(details) {
        runs.push(details);
        return [{ frameId: 0, result: { ok: true } }];
      },
    },
  };
  const pageCall = createPageCall(browserApi, ["content/page-scripts.js"], (tabId) => shared.has(tabId));
  return { pageCall, runs };
}

test("a page call runs in a shared tab", async () => {
  const { pageCall, runs } = setup(new Set([7]));
  assert.deepEqual(await pageCall(7, 0, "__bc", "collect", []), { ok: true });
  assert.equal(runs.length, 1);
});

test("a tab that is no longer shared runs no page script", async () => {
  const { pageCall, runs } = setup(new Set());
  await assert.rejects(pageCall(7, 0, "__bc", "collect", []), (e) => e instanceof OpError && e.kind === "no_tab");
  assert.deepEqual(runs, []);
});
