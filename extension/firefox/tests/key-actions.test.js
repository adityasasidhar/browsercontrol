import { test } from "node:test";
import assert from "node:assert/strict";

// actions.js is a page script: it defines globalThis.__bcActions and touches the DOM
// only when an action runs, so its pure helpers load in Node.
await import("../addon/content/actions.js");
const { keyAction, keyFields, parseKey } = globalThis.__bcActions;

test("Enter in a text input inside a form submits", () => {
  assert.equal(keyAction("Enter", { kind: "input", inForm: true }), "submit");
});

test("Enter in a text input outside a form is dispatched only", () => {
  assert.equal(keyAction("Enter", { kind: "input", inForm: false }), "none");
});

test("Enter on a link activates", () => {
  assert.equal(keyAction("Enter", { kind: "link" }), "activate");
  assert.equal(keyAction("Enter", { kind: "button" }), "activate");
});

test("Tab moves focus forward and Shift+Tab back", () => {
  assert.equal(keyAction("Tab", { kind: "other" }), "focusNext");
  assert.equal(keyAction("Shift+Tab", { kind: "input" }), "focusPrev");
});

test("Escape is dispatched only", () => {
  assert.equal(keyAction("Escape", { kind: "input" }), "none");
});

test("Backspace and Delete edit text fields only", () => {
  assert.equal(keyAction("Backspace", { kind: "input" }), "deleteBack");
  assert.equal(keyAction("Delete", { kind: "contenteditable" }), "deleteForward");
  assert.equal(keyAction("Backspace", { kind: "other" }), "none");
});

test("ControlOrMeta+A selects all", () => {
  assert.equal(keyAction("ControlOrMeta+A", { kind: "input" }), "selectAll");
  assert.equal(keyAction("Control+a", { kind: "other" }), "selectAll");
});

test("other keys are dispatched only", () => {
  for (const key of ["ArrowDown", "Control+T", "F5", "a", "Shift+Enter"]) {
    assert.equal(keyAction(key, { kind: "input", inForm: true }), "none", key);
  }
});

test("parseKey splits modifiers from the key", () => {
  assert.deepEqual(parseKey("Control+Shift+T", false), {
    key: "T", ctrlKey: true, shiftKey: true, altKey: false, metaKey: false,
  });
  assert.deepEqual(parseKey("ControlOrMeta+A", true), {
    key: "A", ctrlKey: false, shiftKey: false, altKey: false, metaKey: true,
  });
  assert.equal(parseKey("+", false).key, "+");
});

test("keyFields gives the code and keyCode pages check", () => {
  assert.deepEqual(keyFields("Enter"), { key: "Enter", code: "Enter", keyCode: 13 });
  assert.deepEqual(keyFields("a"), { key: "a", code: "KeyA", keyCode: 65 });
  assert.deepEqual(keyFields("7"), { key: "7", code: "Digit7", keyCode: 55 });
  assert.deepEqual(keyFields("F5"), { key: "F5", code: "F5", keyCode: 116 });
  assert.deepEqual(keyFields("Space"), { key: " ", code: "Space", keyCode: 32 });
});
