import { test } from "node:test";
import assert from "node:assert/strict";

import { composeBoxes } from "../addon/lib/ops-page.js";

// Frames as webNavigation.getAllFrames reports them: 0 is the top, 5 an iframe in it,
// 9 an iframe inside 5.
const FRAMES = [
  { frameId: 0, parentFrameId: -1 },
  { frameId: 5, parentFrameId: 0 },
  { frameId: 9, parentFrameId: 5 },
];

// A parent frame showing child `childId` at `offset`, with `hidden` boxes (by index)
// covered by something in the parent.
function hitter(owners) {
  const calls = [];
  const hit = async (parentId, childId, boxes) => {
    calls.push([parentId, childId]);
    const owner = owners[childId];
    if (!owner) return null;
    return boxes.map(([x, y, w, h], i) => ({
      box: [x + owner.offset[0], y + owner.offset[1], w, h],
      visible: !(owner.hidden ?? []).includes(i),
    }));
  };
  return { hit, calls };
}

test("composeBoxes offsets a child frame box by its iframe", async () => {
  const { hit } = hitter({ 5: { offset: [100, 200] } });
  const placed = await composeBoxes({ frameId: 5, boxes: [[10, 10, 30, 20]], frames: FRAMES, hit });
  assert.deepEqual(placed, [{ box: [110, 210, 30, 20], visible: true }]);
});

test("composeBoxes walks every ancestor", async () => {
  const { hit, calls } = hitter({ 9: { offset: [5, 5] }, 5: { offset: [100, 200] } });
  const placed = await composeBoxes({ frameId: 9, boxes: [[1, 2, 3, 4]], frames: FRAMES, hit });
  assert.deepEqual(placed, [{ box: [106, 207, 3, 4], visible: true }]);
  assert.deepEqual(calls, [[5, 9], [0, 5]]);
});

test("composeBoxes drops boxes hidden by an ancestor", async () => {
  const { hit } = hitter({ 9: { offset: [0, 0] }, 5: { offset: [0, 0], hidden: [1] } });
  const placed = await composeBoxes({
    frameId: 9, boxes: [[1, 1, 5, 5], [50, 50, 5, 5]], frames: FRAMES, hit,
  });
  assert.deepEqual(placed.map((p) => p.visible), [true, false]);
});

test("composeBoxes stops early when nothing is visible", async () => {
  const { hit, calls } = hitter({ 9: { offset: [0, 0], hidden: [0] }, 5: { offset: [0, 0] } });
  const placed = await composeBoxes({ frameId: 9, boxes: [[1, 1, 5, 5]], frames: FRAMES, hit });
  assert.deepEqual(placed.map((p) => p.visible), [false]);
  assert.deepEqual(calls, [[5, 9]]);
});

test("composeBoxes returns null when a frame in the chain is gone", async () => {
  const { hit } = hitter({ 5: { offset: [0, 0] } });
  assert.equal(await composeBoxes({ frameId: 9, boxes: [[1, 1, 5, 5]], frames: FRAMES, hit }), null);
});

test("the top frame's boxes are already in place", async () => {
  const { hit, calls } = hitter({});
  const placed = await composeBoxes({ frameId: 0, boxes: [[1, 2, 3, 4]], frames: FRAMES, hit });
  assert.deepEqual(placed, [{ box: [1, 2, 3, 4], visible: true }]);
  assert.equal(calls.length, 0);
});
