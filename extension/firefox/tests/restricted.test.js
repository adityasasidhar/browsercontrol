import { test } from "node:test";
import assert from "node:assert/strict";

import { isHostPermissionError, isRestricted } from "../addon/lib/restricted.js";

test("restricted urls", () => {
  for (const url of [
    "about:config",
    "about:newtab",
    "view-source:https://example.com/",
    "moz-extension://abc/popup.html",
    "resource://pdf.js/web/viewer.html",
    "https://addons.mozilla.org/x",
    "https://accounts.firefox.com/signin",
  ]) {
    assert.equal(isRestricted(url), true, url);
  }
  for (const url of ["https://example.com", "http://127.0.0.1:8000/", "https://mozilla.org/"]) {
    assert.equal(isRestricted(url), false, url);
  }
});

test("host permission errors are recognized", () => {
  assert.equal(isHostPermissionError(new Error("Missing host permission for the tab")), true);
  assert.equal(isHostPermissionError(new Error("Missing host permission for the tab, or frames")), true);
  assert.equal(isHostPermissionError(new Error("Invalid tab ID: 3")), false);
});
