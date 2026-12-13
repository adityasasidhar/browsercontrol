// BrowserControl's in-page actions, injected after page-scripts.js into agent tabs only.
//
// Every action re-checks its target the way the server's locate() does (gone, copied,
// hidden, changed, moved), then simulates the input with DOM events. Firefox gives
// extensions no trusted input, so pages see isTrusted === false; some ignore it.
// Failures are returned as {__bcError: {kind, message}} so their kind survives the trip.

(() => {
  const REACT_MS = 150;
  const MODIFIERS = ["Control", "Shift", "Alt", "Meta", "ControlOrMeta"];

  class ActionError extends Error {
    constructor(kind, message) {
      super(message);
      this.kind = kind;
    }
  }

  const fail = (kind, message) => {
    throw new ActionError(kind, message);
  };
  const KEY_CODES = {
    Enter: 13, Tab: 9, Escape: 27, Backspace: 8, Delete: 46, " ": 32, Space: 32,
    ArrowLeft: 37, ArrowUp: 38, ArrowRight: 39, ArrowDown: 40,
    Home: 36, End: 35, PageUp: 33, PageDown: 34,
  };

  // KeyboardEvent key, code and keyCode for a key name ("a", "Enter", "F5").
  function keyFields(name) {
    const key = name === "Space" ? " " : name;
    if (/^[a-z]$/i.test(key)) return { key, code: `Key${key.toUpperCase()}`, keyCode: key.toUpperCase().charCodeAt(0) };
    if (/^[0-9]$/.test(key)) return { key, code: `Digit${key}`, keyCode: key.charCodeAt(0) };
    if (/^F([1-9]|1[0-2])$/.test(key)) return { key, code: key, keyCode: 111 + Number(key.slice(1)) };
    const code = key === " " ? "Space" : key;
    return { key, code, keyCode: KEY_CODES[name] ?? 0 };
  }

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const bc = () => globalThis.__bc;

  // ----- pure helpers (also tested in Node) ---------------------------------

  // "Control+Shift+T" -> the key and its modifier flags. ControlOrMeta is Meta on macOS.
  function parseKey(combo, isMac) {
    const mods = [];
    let rest = String(combo);
    for (;;) {
      const i = rest.indexOf("+");
      if (i <= 0 || i === rest.length - 1) break;
      const mod = rest.slice(0, i);
      if (!MODIFIERS.includes(mod)) break;
      mods.push(mod);
      rest = rest.slice(i + 1);
    }
    const either = mods.includes("ControlOrMeta");
    return {
      key: rest,
      ctrlKey: mods.includes("Control") || (either && !isMac),
      shiftKey: mods.includes("Shift"),
      altKey: mods.includes("Alt"),
      metaKey: mods.includes("Meta") || (either && isMac),
    };
  }

  // The browser action a key would run on the focused element, which BrowserControl
  // performs itself after the key events. "none": the events are dispatched only.
  function keyAction(combo, focused) {
    const k = parseKey(combo, false);
    const kind = focused?.kind ?? "other";
    const textual = ["input", "textarea", "contenteditable"].includes(kind);
    if (k.key === "Tab" && !k.ctrlKey && !k.metaKey && !k.altKey) {
      return k.shiftKey ? "focusPrev" : "focusNext";
    }
    if (k.ctrlKey || k.metaKey || k.altKey || k.shiftKey) {
      const onlyCommand = (k.ctrlKey || k.metaKey) && !k.altKey && !k.shiftKey;
      return onlyCommand && k.key.toLowerCase() === "a" ? "selectAll" : "none";
    }
    if (k.key === "Enter") {
      if (kind === "link" || kind === "button") return "activate";
      return kind === "input" && focused.inForm ? "submit" : "none";
    }
    if (k.key === "Backspace") return textual ? "deleteBack" : "none";
    if (k.key === "Delete") return textual ? "deleteForward" : "none";
    return "none";
  }

  // ----- finding the target --------------------------------------------------

  function deepQueryAll(selector, root = document) {
    const found = [...root.querySelectorAll(selector)];
    for (const el of root.querySelectorAll("*")) {
      if (el.shadowRoot) found.push(...deepQueryAll(selector, el.shadowRoot));
    }
    return found;
  }

  function deepActiveElement(doc) {
    let active = doc.activeElement;
    while (active && active.shadowRoot && active.shadowRoot.activeElement) {
      active = active.shadowRoot.activeElement;
    }
    return active;
  }

  const moved = (a, b) => a.some((v, i) => Math.abs(v - b[i]) > bc().moveTolerancePx);

  // The same checks and reasons as the server's elements.locate().
  async function locate(target) {
    const found = deepQueryAll(`[data-bc-id="${CSS.escape(String(target.ref))}"]`);
    if (found.length === 0) fail("stale", "it is no longer on the page");
    if (found.length > 1) fail("stale", "the page copied it, so the ID is ambiguous");
    const el = found[0];
    // Present, visible and unchanged: checked again after every wait below, so an
    // element removed or replaced while it moves is not mistaken for an animation.
    const check = () => {
      if (!el.isConnected) fail("stale", "it is no longer on the page");
      const live = bc().locate(el);
      if (live.rect[2] < 1 || live.rect[3] < 1) fail("stale", "it is no longer visible");
      if (target.fp !== null && target.fp !== undefined && live.fp !== target.fp) {
        fail("stale", "its content changed");
      }
      return live.rect;
    };
    let last = check();
    if (moved(target.local, last)) {
      // Still in motion is an animation, not a layout change: act on it.
      for (const delay of [bc().settleDelayMs, bc().confirmDelayMs]) {
        await sleep(delay);
        const again = check();
        if (moved(last, again) || !moved(target.local, again)) return el;
        last = again;
      }
      fail("stale", "it moved");
    }
    return el;
  }

  const isReadOnly = (el) => el?.readOnly === true || el?.getAttribute?.("aria-readonly") === "true";

  // `node` is `el` or inside it, across shadow roots.
  function within(el, node) {
    for (let n = node; n; n = n.parentNode ?? n.host) if (n === el) return true;
    return false;
  }

  // The editor a text widget's click focused belongs to it: inside it, named by its
  // aria-controls or aria-owns, or newly focused by the click.
  function belongsTo(el, editor, before) {
    if (!editor) return false;
    if (within(el, editor) || editor !== before) return true;
    const ids = `${el.getAttribute("aria-controls") ?? ""} ${el.getAttribute("aria-owns") ?? ""}`.split(/\s+/);
    return Boolean(editor.id) && ids.includes(editor.id);
  }

  // Implicit submission (HTML): Enter clicks the form's default button, the first
  // submit button in tree order, and does nothing when that button is disabled.
  // Without one, the form submits unless it has several fields that block it.
  const BLOCKS_IMPLICIT_SUBMIT = [
    "text", "search", "url", "tel", "email", "password", "date", "month", "week", "time",
    "datetime-local", "number",
  ];
  function submitImplicitly(form) {
    const fields = [...form.elements];
    const button = fields.find((f) =>
      (f.tagName === "BUTTON" && f.type === "submit") ||
      (f.tagName === "INPUT" && ["submit", "image"].includes(f.type)));
    if (button) {
      if (!isDisabled(button)) button.click();
      return;
    }
    const blocking = fields.filter((f) => f.tagName === "INPUT" && BLOCKS_IMPLICIT_SUBMIT.includes(f.type));
    if (blocking.length > 1) return;
    if (typeof form.requestSubmit === "function") form.requestSubmit();
    else form.submit();
  }

  const isDisabled = (el) =>
    (typeof el.matches === "function" && el.matches(":disabled")) ||
    Boolean(el.closest?.('[aria-disabled="true"]'));

  function inView(el) {
    const r = el.getBoundingClientRect();
    return r.bottom > 0 && r.right > 0 && r.top < innerHeight && r.left < innerWidth;
  }

  function scrollIfNeeded(el) {
    if (!inView(el)) el.scrollIntoView({ block: "center", inline: "nearest" });
  }

  function center(el) {
    const r = el.getBoundingClientRect();
    return [r.left + r.width / 2, r.top + r.height / 2];
  }

  function canScroll(el, axis, direction) {
    const style = getComputedStyle(el);
    const overflow = axis === "y" ? style.overflowY : style.overflowX;
    if (!/(auto|scroll|overlay)/.test(overflow)) return false;
    const [pos, size, view] = axis === "y"
      ? [el.scrollTop, el.scrollHeight, el.clientHeight]
      : [el.scrollLeft, el.scrollWidth, el.clientWidth];
    if (size <= view + 1) return false;
    return direction > 0 ? pos + view < size - 1 : pos > 0;
  }

  function scrollableAt(x, y, dirX, dirY) {
    let el = document.elementFromPoint(x, y);
    while (el && el !== document.body && el !== document.documentElement) {
      if ((dirY && canScroll(el, "y", dirY)) || (dirX && canScroll(el, "x", dirX))) return el;
      el = el.parentElement ?? (el.parentNode instanceof ShadowRoot ? el.parentNode.host : null);
    }
    return null;
  }

  // ----- simulated input -----------------------------------------------------

  // Counts DOM mutations during an action and a short while after, and notices a
  // navigation (the result is returned before the page unloads).
  async function tracked(action) {
    const before = location.href;
    let mutations = 0;
    let leaving = false;
    let onLeave;
    const left = new Promise((resolve) => {
      onLeave = () => {
        leaving = true;
        resolve();
      };
    });
    const observer = new MutationObserver((records) => {
      mutations += records.length;
    });
    observer.observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
    addEventListener("beforeunload", onLeave);
    addEventListener("pagehide", onLeave);
    try {
      await action();
      await Promise.race([sleep(REACT_MS), left]);
    } finally {
      observer.disconnect();
      removeEventListener("beforeunload", onLeave);
      removeEventListener("pagehide", onLeave);
    }
    return { mutations, urlChanged: leaving || location.href !== before };
  }

  function dispatchClicks(el, x, y, button, count) {
    const code = { left: 0, middle: 1, right: 2 }[button] ?? 0;
    const held = { left: 1, middle: 4, right: 2 }[button] ?? 1;
    const base = {
      bubbles: true, cancelable: true, composed: true, view: window,
      clientX: x, clientY: y, button: code,
    };
    const pointer = { pointerId: 1, pointerType: "mouse", isPrimary: true };
    for (let i = 1; i <= count; i++) {
      el.dispatchEvent(new PointerEvent("pointerdown", { ...base, ...pointer, buttons: held, detail: i }));
      el.dispatchEvent(new MouseEvent("mousedown", { ...base, buttons: held, detail: i }));
      if (i === 1 && typeof el.focus === "function") el.focus({ preventScroll: true });
      el.dispatchEvent(new PointerEvent("pointerup", { ...base, ...pointer, buttons: 0, detail: i }));
      el.dispatchEvent(new MouseEvent("mouseup", { ...base, buttons: 0, detail: i }));
      if (button === "left") el.dispatchEvent(new MouseEvent("click", { ...base, detail: i }));
      else if (button === "middle") el.dispatchEvent(new MouseEvent("auxclick", { ...base, detail: i }));
    }
    if (button === "right") el.dispatchEvent(new MouseEvent("contextmenu", { ...base, buttons: 0, detail: 1 }));
    if (button === "left" && count === 2) el.dispatchEvent(new MouseEvent("dblclick", { ...base, detail: 2 }));
  }

  const SAME_TAB_TARGETS = ["", "_self", "_parent", "_top"];

  // The link a click would open in a new tab: a middle click on any link, or a left
  // click on one whose target names another window (target="_blank").
  function newTabLink(el, button) {
    let link = null;
    for (let n = el; n && !link; n = n.parentNode instanceof ShadowRoot ? n.parentNode.host : n.parentNode) {
      if (n.nodeType === 1 && n.matches("a[href], area[href]")) link = n;
    }
    if (!link || !/^(https?|ftp):/i.test(link.href)) return null;
    if (button === "middle") return link;
    const targetName = (link.getAttribute("target") || "").trim().toLowerCase();
    return button === "left" && !SAME_TAB_TARGETS.includes(targetName) ? link : null;
  }

  // Watch the click reach the window, after the page's own handlers: unless the page
  // cancelled it, cancel the browser's (blocked) attempt and report the link instead.
  function interceptNewTab(link, button, onOpen) {
    const type = button === "middle" ? "auxclick" : "click";
    const listener = (event) => {
      if (!event.composedPath().includes(link)) return;
      removeEventListener(type, listener);
      if (!event.defaultPrevented) onOpen(link.href);
      event.preventDefault();
    };
    addEventListener(type, listener);
    return () => removeEventListener(type, listener);
  }

  function clickElement(el, button, count) {
    scrollIfNeeded(el);
    const [x, y] = center(el);
    dispatchClicks(el, x, y, button, count);
  }

  async function clickWatchingLinks(el, button, click) {
    const link = newTabLink(el, button);
    let opened = null;
    const stop = link ? interceptNewTab(link, button, (url) => { opened = url; }) : () => {};
    try {
      const result = await tracked(click);
      return opened ? { ...result, openTab: opened, background: button === "middle" } : result;
    } finally {
      stop();
    }
  }

  function nativeSetter(el) {
    const proto =
      el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype
        : el.tagName === "SELECT" ? HTMLSelectElement.prototype
          : HTMLInputElement.prototype;
    return Object.getOwnPropertyDescriptor(proto, "value").set;
  }

  function setValue(el, value, inputType) {
    nativeSetter(el).call(el, value);
    el.dispatchEvent(new InputEvent("input", { bubbles: true, composed: true, inputType, data: null }));
  }

  // Replace what a text field holds, as Playwright's fill() does.
  function setText(el, text) {
    el.focus({ preventScroll: true });
    if (el.isContentEditable) {
      const selection = el.ownerDocument.getSelection();
      const range = el.ownerDocument.createRange();
      range.selectNodeContents(el);
      selection.removeAllRanges();
      selection.addRange(range);
      const inserted = text
        ? el.ownerDocument.execCommand("insertText", false, text)
        : el.ownerDocument.execCommand("delete", false);
      if (!inserted) {
        el.textContent = text;
        el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: text }));
      }
      return;
    }
    nativeSetter(el).call(el, text);
    el.dispatchEvent(new InputEvent("input", { bubbles: true, composed: true, inputType: "insertText", data: text }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function describeFocus(el) {
    if (!el) return { kind: "other" };
    const tag = el.tagName;
    const role = (el.getAttribute?.("role") || "").toLowerCase();
    if (el.isContentEditable) return { kind: "contenteditable" };
    if (tag === "TEXTAREA") return { kind: "textarea" };
    if (tag === "A" && el.hasAttribute("href")) return { kind: "link" };
    if (role === "link") return { kind: "link" };
    if (tag === "BUTTON" || role === "button") return { kind: "button" };
    if (tag === "INPUT") {
      const type = (el.type || "text").toLowerCase();
      if (["button", "submit", "reset", "image"].includes(type)) return { kind: "button" };
      if (["checkbox", "radio", "file", "range", "color"].includes(type)) return { kind: "other" };
      return { kind: "input", inForm: Boolean(el.form) };
    }
    return { kind: "other" };
  }

  function tabbables() {
    const selector = "a[href], button, input, select, textarea, [tabindex], [contenteditable]";
    return [...document.querySelectorAll(selector)].filter((el) => {
      if (el.tabIndex < 0 || isDisabled(el)) return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== "hidden";
    });
  }

  function moveFocus(from, step) {
    const list = tabbables();
    const next = list[list.indexOf(from) + step] ?? (step > 0 ? list[0] : list.at(-1));
    next?.focus();
  }

  function deleteChar(el, forward) {
    if (el.isContentEditable) {
      el.ownerDocument.execCommand(forward ? "forwardDelete" : "delete", false);
      return;
    }
    const value = el.value ?? "";
    let start;
    let end;
    try {
      start = el.selectionStart;
      end = el.selectionEnd;
    } catch {
      start = end = null;
    }
    if (start === null || end === null) {
      start = end = value.length;
    }
    if (start === end) {
      if (forward) end = Math.min(value.length, end + 1);
      else start = Math.max(0, start - 1);
    }
    setValue(el, value.slice(0, start) + value.slice(end), forward ? "deleteContentForward" : "deleteContentBackward");
    try {
      el.setSelectionRange(start, start);
    } catch {
      // Some input types have no selection.
    }
  }

  function runKeyAction(action, el) {
    switch (action) {
      case "submit":
        submitImplicitly(el.form);
        break;
      case "activate":
        el.click();
        break;
      case "focusNext":
        moveFocus(el, 1);
        break;
      case "focusPrev":
        moveFocus(el, -1);
        break;
      case "deleteBack":
        deleteChar(el, false);
        break;
      case "deleteForward":
        deleteChar(el, true);
        break;
      case "selectAll":
        if (typeof el.select === "function" && ["INPUT", "TEXTAREA"].includes(el.tagName)) el.select();
        else document.getSelection().selectAllChildren(el.isContentEditable ? el : document.body);
        break;
      default:
        break;
    }
  }

  // ----- waiting -------------------------------------------------------------

  // Text that is never shown, so it cannot satisfy a wait for text.
  const NO_TEXT = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "HEAD", "TITLE"]);
  const normalize = (s) => String(s ?? "").replace(/\s+/g, " ").trim().toLowerCase();

  // Button inputs show their value; Playwright's get_by_text matches it.
  const BUTTON_INPUTS = 'input[type="submit" i], input[type="button" i]';
  const isButtonInput = (el) => el.tagName === "INPUT" && (el.type === "submit" || el.type === "button");

  function textOf(node) {
    if (node.nodeType === Node.ELEMENT_NODE && isButtonInput(node)) return node.value;
    let out = "";
    for (const child of node.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) out += child.data;
      else if (child.nodeType === Node.ELEMENT_NODE && !NO_TEXT.has(child.tagName)) out += textOf(child);
    }
    return out;
  }

  // The innermost elements whose text contains `query`, matched like Playwright's
  // get_by_text: case-insensitive, whitespace collapsed. Searches the document and its
  // open shadow roots; text split between a shadow root and the page is not matched.
  function textMatches(query) {
    const q = normalize(query);
    const found = [];
    const has = (node) => normalize(textOf(node)).includes(q);
    const descend = (node) => {
      let inner = false;
      for (const child of node.children) {
        if (!NO_TEXT.has(child.tagName) && has(child)) {
          inner = true;
          descend(child);
        }
      }
      if (!inner) found.push(node instanceof ShadowRoot ? node.host : node);
    };
    const roots = [document.body ?? document.documentElement];
    for (const el of deepQueryAll("*")) if (el.shadowRoot) roots.push(el.shadowRoot);
    for (const root of roots) {
      // textContent is a fast superset check; most polls end here. It leaves out button
      // inputs' values, so a root holding any goes to the full check.
      const maybe = root && (normalize(root.textContent).includes(q) || root.querySelector(BUTTON_INPUTS));
      if (maybe && has(root)) descend(root);
    }
    return found;
  }

  function selectorMatches(selector) {
    try {
      return deepQueryAll(selector);
    } catch {
      return fail("failed", `${JSON.stringify(selector)} is not a valid CSS selector.`);
    }
  }

  // Visible as Playwright means it: a non-empty box, and not visibility: hidden. An
  // element with display: contents has no box of its own; it is visible when one of
  // its children is (an element, or a text node with a non-empty box).
  function shown(el) {
    const style = getComputedStyle(el);
    if (style.display === "contents") {
      for (const child of el.childNodes) {
        if (child.nodeType === Node.ELEMENT_NODE && shown(child)) return true;
        if (child.nodeType === Node.TEXT_NODE && textShown(child)) return true;
      }
      return false;
    }
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && style.visibility === "visible";
  }

  function textShown(node) {
    const range = node.ownerDocument.createRange();
    range.selectNode(node);
    const r = range.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }

  const stateOf = (els) => (els.length === 0 ? "detached" : els.some(shown) ? "visible" : "hidden");

  const frameIdOf = (el) => {
    try {
      return globalThis.browser.runtime.getFrameId(el);
    } catch {
      return -1;
    }
  };

  // ----- the actions ---------------------------------------------------------

  const actions = {
    keyAction,
    parseKey,
    keyFields,

    // In the parent frame: map a child frame's boxes into this frame (FRAME_HIT_JS).
    frameHit(childFrameId, boxes) {
      const owner = deepQueryAll("iframe, frame").find((el) => frameIdOf(el) === childFrameId);
      return owner ? bc().frameHit(owner, boxes) : null;
    },

    async verify(target) {
      await locate(target);
      return {};
    },

    async click(target, button, count) {
      const el = await locate(target);
      if (isDisabled(el)) fail("disabled", "the element is disabled");
      return clickWatchingLinks(el, button, () => clickElement(el, button, count));
    },

    async clickAt(x, y, button, count) {
      let el = document.elementFromPoint(x, y);
      while (el && el.shadowRoot) {
        const inner = el.shadowRoot.elementFromPoint(x, y);
        if (!inner || inner === el) break;
        el = inner;
      }
      if (!el) fail("failed", `There is nothing at (${Math.round(x)}, ${Math.round(y)}) on the page.`);
      if (el.tagName === "IFRAME" || el.tagName === "FRAME") {
        const childId = frameIdOf(el);
        if (childId >= 0) {
          const s = getComputedStyle(el);
          const r = el.getBoundingClientRect();
          const ox = r.left + el.clientLeft + parseFloat(s.paddingLeft || "0");
          const oy = r.top + el.clientTop + parseFloat(s.paddingTop || "0");
          return { descend: childId, x: x - ox, y: y - oy };
        }
      }
      return clickWatchingLinks(el, button, () => dispatchClicks(el, x, y, button, count));
    },

    async fill(target, text) {
      const el = await locate(target);
      if (isDisabled(el)) fail("disabled", "the element is disabled");
      const kind = bc().editKind(el);
      if (kind === "none") return { kind, mutations: 0 };
      const readOnly = () => fail("failed", "The element is read-only, so nothing was typed.");
      if (kind === "fill" && isReadOnly(el)) readOnly();
      let filled = el; // The field typed into: a widget can focus a nested one.
      const { mutations } = await tracked(() => {
        if (kind === "fill") {
          setText(el, text);
          return;
        }
        // A widget that only declares a text role: focus it by clicking, then type.
        // Simulated clicks move no focus by themselves, so a field focused before
        // the click doesn't count unless it belongs to the widget.
        const before = deepActiveElement(el.ownerDocument);
        clickElement(el, "left", 1);
        const editor = deepActiveElement(el.ownerDocument);
        if (!bc().focusIsEditable(el) || !belongsTo(el, editor, before)) {
          fail("failed", "Clicking the element did not focus a text field, so nothing was typed.");
        }
        if (isReadOnly(editor)) readOnly();
        filled = editor;
        setText(editor, text);
      });
      // Whether it is a password field, so the server can keep the text out of its reports.
      const password = filled?.tagName === "INPUT" && filled.type === "password";
      return { kind, mutations, password };
    },

    async press(combo) {
      const focused = deepActiveElement(document);
      if (focused && (focused.tagName === "IFRAME" || focused.tagName === "FRAME")) {
        const childId = frameIdOf(focused);
        if (childId >= 0) return { descend: childId };
      }
      const el = focused && focused !== document.documentElement ? focused : document.body;
      const action = keyAction(combo, describeFocus(el));
      const k = parseKey(combo, /^Mac/.test(navigator.platform));
      const fields = keyFields(k.key);
      const init = {
        ...fields, which: fields.keyCode, bubbles: true, cancelable: true, composed: true,
        ctrlKey: k.ctrlKey, shiftKey: k.shiftKey, altKey: k.altKey, metaKey: k.metaKey,
      };
      const { mutations } = await tracked(() => {
        const allowed = el.dispatchEvent(new KeyboardEvent("keydown", init));
        if (allowed) runKeyAction(action, el);
        el.dispatchEvent(new KeyboardEvent("keyup", init));
      });
      return { emulated: action !== "none", mutations };
    },

    async select(target, option) {
      const el = await locate(target);
      if (isDisabled(el)) fail("disabled", "the element is disabled");
      if (el.tagName !== "SELECT") {
        fail("failed", `The element is a <${el.tagName.toLowerCase()}>, not a <select>. select_option only works on dropdowns.`);
      }
      const options = [...el.options].map((o) => ({ value: o.value, label: o.label || o.text }));
      const match = options.find((o) => o.value === option || o.label === option);
      if (!match) {
        const available = options.map((o) => `'${o.label}' (value='${o.value}')`).join(", ");
        fail("failed", `It has no option matching '${option}'. Available options: ${available || "(none)"}`);
      }
      el.focus({ preventScroll: true });
      setValue(el, match.value, "insertReplacementText");
      el.dispatchEvent(new Event("change", { bubbles: true }));
      return { label: match.label, value: el.value };
    },

    async check(target, checked) {
      const el = await locate(target);
      const type = el.tagName === "INPUT" ? (el.type || "").toLowerCase() : "";
      if (type !== "checkbox" && type !== "radio") {
        fail("failed", "The element is not a checkbox or radio button. check_checkbox only works on those inputs.");
      }
      if (!checked && type === "radio") {
        fail("failed", "The element is a radio button, which cannot be unchecked. Select a different radio in the group instead.");
      }
      if (isDisabled(el)) fail("disabled", "the element is disabled");
      scrollIfNeeded(el);
      const hit = bc().checkHit(el);
      if (hit === "covered") {
        fail("failed", "The element is covered by another element (for example a dialog or banner). Close or dismiss it first.");
      }
      if (el.checked !== checked) {
        // A hidden input under a styled replacement is clicked directly.
        if (hit === "self") clickElement(el, "left", 1);
        else el.click();
      }
      if (el.checked !== checked) {
        fail("failed", `It did not change: checked is still ${el.checked}. The page may be preventing the change.`);
      }
      return { checked: el.checked };
    },

    // Like a mouse wheel over the middle of the viewport: the innermost box there that
    // can scroll that way moves, else the page.
    scroll({ dx = 0, dy = 0, edge = null }) {
      const wantY = edge === "top" ? -1 : edge === "bottom" ? 1 : Math.sign(dy);
      const box = scrollableAt(innerWidth / 2, innerHeight / 2, Math.sign(dx), wantY);
      const target = box ?? document.scrollingElement ?? document.documentElement;
      if (edge === "top") target.scrollTo({ top: 0, behavior: "instant" });
      else if (edge === "bottom") target.scrollTo({ top: target.scrollHeight, behavior: "instant" });
      else target.scrollBy({ left: dx, top: dy, behavior: "instant" });
      return {};
    },

    async scrollIntoView(target) {
      const el = await locate(target);
      el.scrollIntoView({ block: "center", inline: "nearest" });
      return {};
    },

    async readText(target) {
      const el = await locate(target);
      return { text: String(bc().readText(el) ?? "") };
    },

    html() {
      const doctype = document.doctype ? new XMLSerializer().serializeToString(document.doctype) : "";
      return { html: doctype + document.documentElement.outerHTML, title: document.title, url: location.href };
    },

    findReveal(tag, scroll) {
      const el = deepQueryAll(`[data-bc-find="${CSS.escape(String(tag))}"]`)[0];
      if (!el) fail("not_found", "the match is no longer on the page");
      if (scroll) scrollIfNeeded(el);
      return bc().ref(el);
    },

    // wait_for's probe of this frame. For the text and the selector: "visible" when a
    // match is shown, "hidden" when there are matches but none is shown, "detached"
    // when there is none; null when not asked.
    waitProbe({ text = null, selector = null }) {
      return {
        text: text === null ? null : stateOf(textMatches(text)),
        selector: selector === null ? null : stateOf(selectorMatches(String(selector))),
      };
    },
  };

  // Every action reports failures as data, so the kind reaches the server intact.
  const wrapped = {};
  for (const [name, fn] of Object.entries(actions)) {
    wrapped[name] = ["keyAction", "parseKey", "keyFields"].includes(name)
      ? fn
      : async (...args) => {
        try {
          return await fn(...args);
        } catch (error) {
          return { __bcError: { kind: error.kind ?? "failed", message: String(error.message ?? error) } };
        }
      };
  }
  globalThis.__bcActions = Object.freeze(wrapped);
})();
