"""Turn a session's action log into a replayable Playwright test.

Element IDs only mean something against one screenshot, so every logged action
records the element by stable locators instead: test id, ARIA role and name,
label, placeholder, text, or a CSS path. Each candidate is checked against the
live page before the action runs and the first one that matches exactly that
element is kept.
"""

import json
import re
from typing import Any

from playwright.async_api import ElementHandle, Frame, Locator

# Runs on the element. Returns candidate locators, best first.
DESCRIBE_JS = r"""
el => {
    const clean = s => (s || '').replace(/\s+/g, ' ').trim();
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute('type') || '').toLowerCase();
    const implicitRole = () => {
        if (tag === 'a' && el.hasAttribute('href')) return 'link';
        if (tag === 'button') return 'button';
        if (tag === 'select') return el.multiple || el.size > 1 ? 'listbox' : 'combobox';
        if (tag === 'textarea') return 'textbox';
        if (/^h[1-6]$/.test(tag)) return 'heading';
        if (tag !== 'input') return '';
        if (['button', 'submit', 'reset', 'image'].includes(type)) return 'button';
        if (['checkbox', 'radio'].includes(type)) return type;
        if (type === 'search') return 'searchbox';
        if (type === 'number') return 'spinbutton';
        if (['', 'text', 'email', 'tel', 'url'].includes(type)) {
            return el.hasAttribute('list') ? 'combobox' : 'textbox';
        }
        return '';
    };
    const role = (el.getAttribute('role') || '').split(' ')[0] || implicitRole();
    let label = el.getAttribute('aria-label') || '';
    const labelledBy = el.getAttribute('aria-labelledby');
    if (!label && labelledBy) {
        label = labelledBy.split(/\s+/)
            .map(id => (el.ownerDocument.getElementById(id) || {}).textContent || '').join(' ');
    }
    if (!label && el.labels && el.labels.length) {
        label = Array.from(el.labels).map(l => l.textContent).join(' ');
    }
    label = clean(label);
    const text = clean(el.innerText || (el.matches('text, text *') ? el.textContent : ''));
    const nameFromText = ['button', 'link', 'checkbox', 'radio', 'tab', 'menuitem', 'option',
                          'heading', 'switch'].includes(role);
    let name = label || (nameFromText ? text : '');
    if (!name && tag === 'input' && ['button', 'submit', 'reset'].includes(type)) {
        name = clean(el.value);
    }
    if (!name) name = clean(el.getAttribute('title'));
    if (!name && ['textbox', 'searchbox', 'combobox'].includes(role)) {
        name = clean(el.getAttribute('placeholder'));
    }

    const out = [];
    const testId = el.getAttribute('data-testid');
    if (testId) out.push({kind: 'testid', value: testId});
    if (role && name && name.length <= 80) out.push({kind: 'role', role, name});
    const isField = ['input', 'textarea', 'select'].includes(tag);
    if (label && isField && label.length <= 80) out.push({kind: 'label', value: label});
    const placeholder = el.getAttribute('placeholder');
    if (placeholder) out.push({kind: 'placeholder', value: placeholder});
    if (text && !isField && text.length <= 60) out.push({kind: 'text', value: text});
    if (el.id && /^[A-Za-z][\w-]*$/.test(el.id)) out.push({kind: 'css', value: '#' + el.id});
    const nameAttr = el.getAttribute('name');
    if (nameAttr && /^[\w.\-\[\]]+$/.test(nameAttr)) {
        out.push({kind: 'css', value: `${tag}[name="${nameAttr}"]`});
    }

    // Structural fallback: nth-of-type steps up to an id, crossing open shadow
    // roots with a descendant combinator (Playwright's CSS pierces them).
    const steps = [];
    let node = el;
    while (node && node.nodeType === 1) {
        const t = node.tagName.toLowerCase();
        if (node !== el && node.id && /^[A-Za-z][\w-]*$/.test(node.id)) {
            steps.unshift('#' + node.id);
            break;
        }
        const parent = node.parentNode;
        let step = t;
        if (parent && parent.children) {
            const same = Array.from(parent.children).filter(c => c.tagName === node.tagName);
            if (same.length > 1) step += `:nth-of-type(${same.indexOf(node) + 1})`;
        }
        steps.unshift(step);
        if (parent instanceof ShadowRoot) {
            steps.unshift('\u00a7');
            node = parent.host;
        } else {
            node = parent;
        }
        if (t === 'body') break;
    }
    const css = steps.join(' > ').split(' > \u00a7 > ').join(' ');
    out.push({kind: 'css', value: css});
    return {candidates: out, password: type === 'password', tag};
}
"""


def _build(frame: Frame, candidate: dict[str, Any]) -> Locator:
    kind = candidate["kind"]
    if kind == "testid":
        return frame.get_by_test_id(candidate["value"])
    if kind == "role":
        return frame.get_by_role(candidate["role"], name=candidate["name"], exact=True)
    if kind == "label":
        return frame.get_by_label(candidate["value"], exact=True)
    if kind == "placeholder":
        return frame.get_by_placeholder(candidate["value"], exact=True)
    if kind == "text":
        return frame.get_by_text(candidate["value"], exact=True)
    return frame.locator(candidate["value"])


async def _pick(frame: Frame, handle: ElementHandle, info: dict[str, Any]) -> dict[str, Any]:
    """The first candidate that resolves to exactly this element (CSS path as a last resort)."""
    for candidate in info["candidates"]:
        try:
            located = _build(frame, candidate)
            if await located.count() != 1:
                continue
            if await located.evaluate("(el, target) => el === target", handle):
                return dict(candidate)
        except Exception:  # nosec B112 - a candidate that fails to build is skipped
            continue
    return {**info["candidates"][-1], "first": True}


async def describe_target(locator: Locator) -> dict[str, Any]:
    """Describe an element so a generated test can find it again without SoM IDs."""
    handle = await locator.element_handle(timeout=2000)
    if handle is None:
        raise ValueError("element is gone")
    frame = await handle.owner_frame()
    if frame is None:
        raise ValueError("element has no frame")
    info = await handle.evaluate(DESCRIBE_JS)
    target = await _pick(frame, handle, info)
    target["password"] = bool(info.get("password"))

    # Each enclosing <iframe>, outermost first, described the same way.
    frames: list[dict[str, Any]] = []
    current = frame
    while current.parent_frame is not None:
        owner = await current.frame_element()
        frames.insert(
            0, await _pick(current.parent_frame, owner, await owner.evaluate(DESCRIBE_JS))
        )
        current = current.parent_frame
    target["frames"] = frames
    return target


# ----- rendering ---------------------------------------------------------------

_q = json.dumps


def _locator_py(target: dict[str, Any]) -> str:
    base = "page"
    for frame in target.get("frames", []):
        base += f".frame_locator({_q(_css_or_any(frame))})"
    kind = target["kind"]
    if kind == "testid":
        expr = f"{base}.get_by_test_id({_q(target['value'])})"
    elif kind == "role":
        expr = f"{base}.get_by_role({_q(target['role'])}, name={_q(target['name'])}, exact=True)"
    elif kind == "label":
        expr = f"{base}.get_by_label({_q(target['value'])}, exact=True)"
    elif kind == "placeholder":
        expr = f"{base}.get_by_placeholder({_q(target['value'])}, exact=True)"
    elif kind == "text":
        expr = f"{base}.get_by_text({_q(target['value'])}, exact=True)"
    else:
        expr = f"{base}.locator({_q(target['value'])})"
    return expr + (".first" if target.get("first") else "")


def _locator_ts(target: dict[str, Any]) -> str:
    base = "page"
    for frame in target.get("frames", []):
        base += f".frameLocator({_q(_css_or_any(frame))})"
    kind = target["kind"]
    if kind == "testid":
        expr = f"{base}.getByTestId({_q(target['value'])})"
    elif kind == "role":
        expr = (
            f"{base}.getByRole({_q(target['role'])}, {{ name: {_q(target['name'])}, exact: true }})"
        )
    elif kind == "label":
        expr = f"{base}.getByLabel({_q(target['value'])}, {{ exact: true }})"
    elif kind == "placeholder":
        expr = f"{base}.getByPlaceholder({_q(target['value'])}, {{ exact: true }})"
    elif kind == "text":
        expr = f"{base}.getByText({_q(target['value'])}, {{ exact: true }})"
    else:
        expr = f"{base}.locator({_q(target['value'])})"
    return expr + (".first()" if target.get("first") else "")


def _attr(value: Any) -> str:
    """A quoted attribute value for a CSS or Playwright selector."""
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _css_or_any(frame_target: dict[str, Any]) -> str:
    """frame_locator() takes a selector; role/text candidates become internal selectors."""
    kind = frame_target["kind"]
    if kind == "css":
        return str(frame_target["value"])
    if kind == "testid":
        return f"[data-testid={_attr(frame_target['value'])}]"
    if kind == "role":
        return f"internal:role={frame_target['role']}[name={_attr(frame_target['name'])}s]"
    return "iframe"


def _glob_regex(glob: str) -> str:
    """An fnmatch glob (``*``, ``?``, ``[...]``) as an anchored regex Python and JS both read.

    url_matches() matches globs with fnmatch, where ``*`` also crosses ``/``.
    Playwright reads a glob string its own way (``*`` stops at ``/``), so the
    generated test gets this regex instead.
    """
    out, i = ["^"], 0
    while i < len(glob):
        char, i = glob[i], i + 1
        if char == "*":
            out.append(".*")
        elif char == "?":
            out.append(".")
        elif char != "[":
            out.append(re.escape(char))
        else:
            # Like fnmatch: a "!" and then a "]" right after "[" are part of the set.
            start = i + (glob[i : i + 1] == "!")
            end = glob.find("]", start + (glob[start : start + 1] == "]"))
            if end < 0:
                out.append(re.escape(char))
                continue
            members, i = glob[i:end], end + 1
            negate = members.startswith("!")
            members = members[negate:].replace("\\", "\\\\").replace("[", "\\[")
            members = members.replace("]", "\\]")
            if not negate and members.startswith("^"):
                members = "\\" + members
            out.append(f"[{'^' if negate else ''}{members}]")
    return "".join(out) + "$"


def _url_matcher(pattern: str, py: bool) -> str:
    """A regex matching the URLs url_matches() accepts for a ``re:``, glob, or substring pattern.

    Always a regex: Playwright compares a to_have_url() string exactly and reads a
    route() string as its own glob, so a string would match different URLs.
    """
    if pattern.startswith("re:"):
        regex = pattern[3:]
    elif "*" in pattern or "?" in pattern:
        regex = _glob_regex(pattern)
    elif py:
        return f"re.compile(re.escape({_q(pattern)}))"
    else:
        regex = re.escape(pattern)
    return f"re.compile({_q(regex)})" if py else f"new RegExp({_q(regex)})"


def _assert_url(pattern: str, py: bool) -> str:
    """expect(page).to_have_url() for a url_matches pattern: regex, glob, or substring."""
    arg = _url_matcher(pattern, py)
    return f"expect(page).to_have_url({arg})" if py else f"await expect(page).toHaveURL({arg});"


def _num(value: Any) -> str:
    """A number as a literal Python and JS both read: 10 for 10.0, else its shortest form."""
    number = float(value)
    return str(int(number)) if number.is_integer() else repr(number)


def _set_viewport(size: dict[str, Any], py: bool) -> str:
    width, height = int(size["width"]), int(size["height"])
    if py:
        return f'page.set_viewport_size({{"width": {width}, "height": {height}}})'
    return f"await page.setViewportSize({{ width: {width}, height: {height} }});"


def _on_each_tab(py: bool, *commands: str) -> list[str]:
    """Apply page setters to every open tab while keeping page as the active tab."""
    start = (
        "for tab in page.context.pages:" if py else "for (const tab of page.context().pages()) {"
    )
    indent = "    " if py else "  "
    lines = [start, *(indent + command.replace("page.", "tab.", 1) for command in commands)]
    return lines if py else [*lines, "}"]


def _emulate_step(action: dict[str, Any], py: bool, setup: dict[str, str]) -> list[str]:
    """Lines for one emulate() setting. ``setup`` collects what every new tab gets again.

    Playwright only sets the timezone, user agent, touch, and throttling when it
    creates a context, so those become comments that say so.
    """
    kind = action["action"].removeprefix("emulate_")
    end, aw, note = ("", "", "#") if py else (";", "await ", "//")
    ctx = "page.context" if py else "page.context()"
    reload = f"{aw}page.reload(){end}"
    if kind == "viewport":
        setup["viewport"] = _set_viewport(action, py)
        return _on_each_tab(py, setup["viewport"])
    if kind == "device":
        name, size = action.get("device"), _set_viewport(action["viewport"], py)
        if not name:  # back to the desktop: new tabs get no override
            setup.pop("viewport", None)
            return [*_on_each_tab(py, size), reload]
        setup["viewport"] = size
        return [
            f"{note} emulate(device={_q(name)}) replays the screen size only: the user agent "
            "and touch input need a new context",
            *_on_each_tab(py, size),
            reload,
        ]
    if kind == "color_scheme":
        scheme = _q(action["scheme"])
        setup["color_scheme"] = (
            f"page.emulate_media(color_scheme={scheme})"
            if py
            else f"await page.emulateMedia({{ colorScheme: {scheme} }});"
        )
        return _on_each_tab(py, setup["color_scheme"])
    if kind == "geolocation":
        coords = [(key, _num(action[key])) for key in ("latitude", "longitude", "accuracy")]
        if py:
            where = "{" + ", ".join(f'"{key}": {value}' for key, value in coords) + "}"
            return [
                f'{ctx}.grant_permissions(["geolocation"])',
                f"{ctx}.set_geolocation({where})",
            ]
        where = "{ " + ", ".join(f"{key}: {value}" for key, value in coords) + " }"
        return [
            f'await {ctx}.grantPermissions(["geolocation"]);',
            f"await {ctx}.setGeolocation({where});",
        ]
    set_offline = f"{aw}{ctx}.{'set_offline' if py else 'setOffline'}"
    online = "False" if py else "false"
    if kind == "network":
        profile = action["profile"]
        offline = ("True" if py else "true") if profile == "offline" else online
        lines = [f"{set_offline}({offline}){end}"]
        if profile not in ("offline", "none"):
            lines.append(
                f"{note} emulate(network={_q(profile)}) is not replayed: throttling needs a "
                "Chromium CDP session"
            )
        return lines
    if kind == "timezone":
        option = "timezone_id" if py else "timezoneId"
        return [
            f"{note} emulate(timezone={_q(action['timezone'])}) is not replayed: set {option} "
            "when creating the context"
        ]
    if kind == "reset":
        setup.clear()
        media = (
            'page.emulate_media(color_scheme="null")'
            if py
            else "await page.emulateMedia({ colorScheme: null });"
        )
        clear = "clear_permissions" if py else "clearPermissions"
        return [
            f"{aw}{ctx}.{clear}(){end}",
            f"{set_offline}({online}){end}",
            *_on_each_tab(py, _set_viewport(action["viewport"], py), media),
            reload,
        ]
    return [f"{note} {action['action']}: not supported by the generator"]


def _page_step(action: dict[str, Any], py: bool, setup: dict[str, str]) -> list[str] | None:
    """Lines for an action on the page, its tabs, or its context; None for other kinds.

    ``page`` is the active tab: opening, switching, or closing tabs reassigns it.
    """
    kind = action["action"]
    end, aw = ("", "") if py else (";", "await ")
    ctx = "page.context" if py else "page.context()"
    pages = "page.context.pages" if py else "page.context().pages()"
    if kind.startswith("emulate_"):
        return _emulate_step(action, py, setup)
    if kind == "drag_at":
        x, y, to_x, to_y = (
            _num(round(float(action[axis]), 2)) for axis in ("x", "y", "to_x", "to_y")
        )
        count = int(action.get("steps", 12))
        steps = f"steps={count}" if py else f"{{ steps: {count} }}"
        return [
            f"{aw}page.mouse.move({x}, {y}){end}",
            f"{aw}page.mouse.down(){end}",
            f"{aw}page.mouse.move({to_x}, {to_y}, {steps}){end}",
            f"{aw}page.mouse.up(){end}",
        ]
    if kind == "click_at":
        x, y = (_num(round(float(action[axis]), 2)) for axis in ("x", "y"))
        button, count = action.get("button", "left"), int(action.get("click_count", 1))
        opts = [("button", _q(button))] if button != "left" else []
        if count != 1:
            opts.append(("click_count" if py else "clickCount", str(count)))
        if not opts:
            extra = ""
        elif py:
            extra = ", " + ", ".join(f"{key}={value}" for key, value in opts)
        else:
            extra = ", { " + ", ".join(f"{key}: {value}" for key, value in opts) + " }"
        return [f"{aw}page.mouse.click({x}, {y}{extra}){end}"]
    if kind == "unmock":
        pattern = action.get("pattern")
        if pattern is None:
            return [f"{aw}{ctx}.{'unroute_all' if py else 'unrouteAll'}(){end}"]
        return [f"{aw}{ctx}.unroute({_url_matcher(pattern, py)}){end}"]
    if kind == "tab_new":
        new_page = f"{aw}{ctx}.{'new_page' if py else 'newPage'}()"
        lines = [f"page = {new_page}{end}", *setup.values()]
        if action.get("url"):
            lines.append(f"{aw}page.goto({_q(action['url'])}){end}")
        return lines
    if kind == "tab_switch":
        front = "bring_to_front" if py else "bringToFront"
        return [f"page = {pages}[{int(action['index'])}]{end}", f"{aw}page.{front}(){end}"]
    if kind == "tab_close":
        if not action.get("active"):
            return [f"{aw}{pages}[{int(action['index'])}].close(){end}"]
        # Like the server: the last tab becomes active, or a new one if none is left.
        close = f"{aw}page.close(){end}"
        if setup:
            if py:
                return [
                    close,
                    f"if {pages}:",
                    f"    page = {pages}[-1]",
                    "else:",
                    f"    page = {ctx}.new_page()",
                    *(f"    {command}" for command in setup.values()),
                ]
            return [
                close,
                f"if ({pages}.length) {{",
                f"  page = {pages}[{pages}.length - 1];",
                "} else {",
                f"  page = await {ctx}.newPage();",
                *(f"  {command}" for command in setup.values()),
                "}",
            ]
        if py:
            fallback = f"{pages}[-1] if {pages} else {ctx}.new_page()"
        else:
            fallback = f"{pages}.at(-1) ?? (await {ctx}.newPage())"
        return [close, f"page = {fallback}{end}"]
    return None


def _step(
    action: dict[str, Any], lang: str, secrets: list[str], setup: dict[str, str]
) -> list[str]:
    """Lines for one logged action in Python ("py") or TypeScript ("ts")."""
    py = lang == "py"
    kind = action["action"]
    target = action.get("target")
    loc = (_locator_py(target) if py else _locator_ts(target)) if target else None
    end = "" if py else ";"
    aw = "" if py else "await "

    page_lines = _page_step(action, py, setup)
    if page_lines is not None:
        return page_lines
    if kind == "navigate":
        return [f"{aw}page.goto({_q(action['url'])}){end}"]
    if kind in ("back", "forward", "reload"):
        name = {
            "back": "go_back" if py else "goBack",
            "forward": "go_forward" if py else "goForward",
        }
        return [f"{aw}page.{name.get(kind, 'reload')}(){end}"]
    if kind == "press":
        return [f"{aw}page.keyboard.press({_q(action['key'])}){end}"] * int(action.get("count", 1))
    if kind == "scroll":
        return [f"{aw}page.mouse.wheel({action.get('dx', 0)}, {action.get('dy', 0)}){end}"]
    if kind == "scroll_at":  # A panel: the wheel scrolls whatever is under the mouse.
        x, y = (_num(round(float(action[axis]), 2)) for axis in ("x", "y"))
        return [
            f"{aw}page.mouse.move({x}, {y}){end}",
            f"{aw}page.mouse.wheel({action['dx']}, {action['dy']}){end}",
        ]
    if kind == "wait":
        fn = "wait_for_timeout" if py else "waitForTimeout"
        return [f"{aw}page.{fn}({int(action['ms'])}){end}"]
    if kind == "wait_for_text":
        text = _q(action["text"])
        if py:
            return [f"expect(page.get_by_text({text}).filter(visible=True).first).to_be_visible()"]
        return [
            f"await expect(page.getByText({text}).filter({{ visible: true }}).first()).toBeVisible();"
        ]
    if kind == "dialog":
        prompt = action.get("prompt_text")
        if action.get("accept"):
            answer = f"accept({_q(prompt)})" if prompt is not None else "accept()"
        else:
            answer = "dismiss()"
        if py:
            return [f'page.once("dialog", lambda dialog: dialog.{answer})']
        return [f'page.once("dialog", (dialog) => dialog.{answer});']
    if kind == "mock":
        # Context-wide, like the server's mocks, so they reach every tab.
        ctx = "page.context" if py else "page.context()"
        pattern = _url_matcher(action["pattern"], py)
        if action.get("abort"):
            return [
                f"{aw}{ctx}.route({pattern}, {'lambda route: route.abort()' if py else '(route) => route.abort()'}){end}"
            ]
        status, body, ctype = (
            action.get("status", 200),
            _q(action.get("body", "")),
            _q(action.get("content_type", "text/plain")),
        )
        headers = action.get("headers")
        if py:
            extra = f", headers={_q(headers)}" if headers else ""
            return [
                f"{ctx}.route({pattern}, lambda route: route.fulfill(status={status}, body={body}, content_type={ctype}{extra}))"
            ]
        extra = f", headers: {_q(headers)}" if headers else ""
        return [
            f"await {ctx}.route({pattern}, (route) => route.fulfill({{ status: {status}, body: {body}, contentType: {ctype}{extra} }}));"
        ]

    if kind == "assert_url":
        return [_assert_url(action["pattern"], py)]
    if kind == "assert_text" and loc is None:
        text = _q(action["text"])
        if action.get("present", True):
            if py:
                return [
                    f"expect(page.get_by_text({text}).filter(visible=True).first).to_be_visible()"
                ]
            return [
                f"await expect(page.getByText({text}).filter({{ visible: true }}).first()).toBeVisible();"
            ]
        if py:
            return [f"expect(page.get_by_text({text}).filter(visible=True)).to_have_count(0)"]
        return [f"await expect(page.getByText({text}).filter({{ visible: true }})).toHaveCount(0);"]

    if loc is None:
        return [f"{'#' if py else '//'} {kind}: not replayable (element could not be described)"]
    if kind == "click":
        count, button = int(action.get("click_count", 1)), action.get("button", "left")
        opts: list[tuple[str, str]] = []
        if button != "left":
            opts.append(("button", _q(button)))
        method = "dblclick" if count == 2 else "click"
        if count not in (1, 2):
            opts.append(("click_count" if py else "clickCount", str(count)))
        if py:
            arg = ", ".join(f"{k}={v}" for k, v in opts)
        else:
            arg = "{ " + ", ".join(f"{k}: {v}" for k, v in opts) + " }" if opts else ""
        return [f"{aw}{loc}.{method}({arg}){end}"]
    if kind == "fill":
        if target and target.get("password"):
            var = f"BC_SECRET_{len(secrets) + 1}"
            secrets.append(var)
            value = f'os.environ["{var}"]' if py else f"process.env.{var}!"
        else:
            value = _q(action.get("text", ""))
        return [f"{aw}{loc}.fill({value}){end}"]
    if kind == "assert_text":
        text = _q(action["text"])
        present = action.get("present", True)
        if py:
            fn = "to_contain_text" if present else "not_to_contain_text"
            return [f"expect({loc}).{fn}({text})"]
        return [f"await expect({loc}).{'' if present else 'not.'}toContainText({text});"]
    if kind == "assert_value":
        if "text" not in action:
            return [f"{'#' if py else '//'} assert_value: password field value not recorded"]
        fn = "to_have_value" if py else "toHaveValue"
        return [f"{aw}expect({loc}).{fn}({_q(action['text'])}){end}"]
    if kind == "hover":
        return [f"{aw}{loc}.hover(){end}"]
    if kind == "select":
        fn = "select_option" if py else "selectOption"
        return [f"{aw}{loc}.{fn}({_q(action['option'])}){end}"]
    if kind == "check":
        fn = "set_checked" if py else "setChecked"
        flag = (
            ("True" if py else "true")
            if action.get("checked", True)
            else ("False" if py else "false")
        )
        return [f"{aw}{loc}.{fn}({flag}){end}"]
    if kind == "upload":
        fn = "set_input_files" if py else "setInputFiles"
        return [f"{aw}{loc}.{fn}({_q(action['path'])}){end}"]
    if kind == "drag":
        dest = action.get("dest")
        if not dest:
            return [f"{'#' if py else '//'} drag: drop target could not be described"]
        dest_loc = _locator_py(dest) if py else _locator_ts(dest)
        fn = "drag_to" if py else "dragTo"
        return [f"{aw}{loc}.{fn}({dest_loc}){end}"]
    return [f"{'#' if py else '//'} {kind}: not supported by the generator"]


def _test_name(name: str) -> str:
    slug = re.sub(r"\W+", "_", name.strip().lower()).strip("_")
    return slug or "recorded_session"


def render_test(actions: list[dict[str, Any]], name: str, language: str = "python") -> str:
    """Render logged actions as a pytest-playwright (python) or @playwright/test (typescript) test."""
    slug = _test_name(name)
    secrets: list[str] = []
    setup: dict[str, str] = {}
    if language == "typescript":
        body = [line for action in actions for line in _step(action, "ts", secrets, setup)]
        header = ["import { test, expect } from '@playwright/test';", ""]
        if secrets:
            header.append(f"// Set these environment variables first: {', '.join(secrets)}")
        lines = [*header, f"test({_q(slug)}, async ({{ page }}) => {{"]
        lines += [f"  {line}" for line in body] or ["  // no actions were recorded"]
        lines.append("});")
        return "\n".join(lines) + "\n"
    if language != "python":
        raise ValueError(f"Unsupported language {language!r}: use 'python' or 'typescript'")

    body = [line for action in actions for line in _step(action, "py", secrets, setup)]
    lines = ['"""Generated by BrowserControl from a recorded agent session."""', ""]
    stdlib = [
        m for m, used in (("os", secrets), ("re", any("re.compile" in b for b in body))) if used
    ]
    lines += [f"import {m}" for m in stdlib] + ([""] if stdlib else [])
    lines += ["from playwright.sync_api import Page, expect", "", ""]
    if secrets:
        lines.append(f"# Set these environment variables first: {', '.join(secrets)}")
    lines.append(f"def test_{slug}(page: Page) -> None:")
    lines += [f"    {line}" for line in body] or ["    pass  # no actions were recorded"]
    return "\n".join(lines) + "\n"
