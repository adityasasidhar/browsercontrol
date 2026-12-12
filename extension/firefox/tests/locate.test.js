import { test } from "node:test";
import assert from "node:assert/strict";

// A one-element page: `frames` are what __bc.locate reports on each look, and the
// element leaves the page once `detachAfter` looks have been taken.
function page({ frames, detachAfter = Infinity }) {
  const el = { isConnected: true };
  let looks = 0;
  globalThis.CSS = { escape: (s) => s };
  globalThis.document = { querySelectorAll: (sel) => (sel === "*" || !el.isConnected ? [] : [el]) };
  globalThis.__bc = {
    settleDelayMs: 0,
    confirmDelayMs: 0,
    moveTolerancePx: 2,
    locate() {
      const frame = el.isConnected ? frames[Math.min(looks, frames.length - 1)] : { rect: [0, 0, 0, 0], fp: null };
      looks += 1;
      if (looks >= detachAfter) el.isConnected = false;
      return frame;
    },
  };
}

await import("../addon/content/actions.js");
const { verify } = globalThis.__bcActions;
const TARGET = { ref: "g1f0-1", fp: "fp", local: [0, 0, 10, 10] };

test("an element that is still moving is acted on", async () => {
  page({ frames: [{ rect: [40, 0, 10, 10], fp: "fp" }, { rect: [60, 0, 10, 10], fp: "fp" }] });
  assert.deepEqual(await verify(TARGET), {});
});

test("an element removed while it moves is stale, not acted on", async () => {
  page({ frames: [{ rect: [40, 0, 10, 10], fp: "fp" }], detachAfter: 1 });
  const result = await verify(TARGET);
  assert.equal(result.__bcError?.kind, "stale");
});

test("an element whose content changes while it moves is stale", async () => {
  page({ frames: [{ rect: [40, 0, 10, 10], fp: "fp" }, { rect: [60, 0, 10, 10], fp: "other" }] });
  const result = await verify(TARGET);
  assert.equal(result.__bcError?.kind, "stale");
  assert.match(result.__bcError.message, /content changed/);
});
