"""The Firefox tab handle and attachment, against a scripted bridge."""

import base64
from typing import Any

import pytest

from browsercontrol.elements import ElementNotFoundError, StaleElementError
from browsercontrol.firefox.attachment import (
    ElementDisabledError,
    FillResult,
    FirefoxAttachment,
    FirefoxRestrictedError,
    NoSharedTabError,
)
from browsercontrol.firefox.bridge import BridgeError
from browsercontrol.firefox.tab import ElementRef, FirefoxTab
from browsercontrol.session import Session
from browsercontrol.som import SetOfMarks
from tests.firefox_fakes import FakeBridge, raw_element


def _attached(answers: dict[str, Any] | None = None, *tab_ids: int) -> FirefoxAttachment:
    fake = FakeBridge(answers)
    att = FirefoxAttachment(fake)  # type: ignore[arg-type]
    for tab_id in tab_ids or (7,):
        fake.emit(
            {"event": "tabShared", "tabId": tab_id, "title": f"T{tab_id}", "url": "https://a/"}
        )
    att.apply_events(Session("default"))
    return att


def _fake(att: FirefoxAttachment) -> FakeBridge:
    fake = att.bridge
    assert isinstance(fake, FakeBridge)
    return fake


REF = ElementRef(3, 7, 0, "g1f0-3", "fp", (0.0, 0.0, 10.0, 10.0))


@pytest.mark.asyncio
async def test_collect_maps_frames_into_place_entries() -> None:
    fake = FakeBridge(
        {
            "collect": {
                "url": "https://a/",
                "doc": "d1",
                "elements": [raw_element("g1f0-1", 101, 202)],
            }
        }
    )
    elements, doc = await FirefoxTab(fake, 7, "https://a/").collect(1)  # type: ignore[arg-type]
    elem = elements[0]
    assert elem["_frame"] == 0 and elem["_local"] == (1, 2, 30, 10)
    assert (elem["x"], elem["y"]) == (101, 202) and elem["centerX"] == 116
    assert "box" not in elem and "frameId" not in elem and doc == "d1"
    assert fake.calls == [("collect", {"tabId": 7, "generation": 1})]


@pytest.mark.asyncio
async def test_capture_decodes_png() -> None:
    fake = FakeBridge({"capture": {"png": base64.b64encode(b"\x89PNG-bytes").decode()}})
    assert await FirefoxTab(fake, 7, "u").capture() == b"\x89PNG-bytes"  # type: ignore[arg-type]


def test_tab_key_names_the_firefox_tab() -> None:
    assert FirefoxTab(FakeBridge(), 7, "u").key == ("firefox", 7)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_stale_kind_maps_to_stale_element_error() -> None:
    att = _attached({"click": BridgeError("stale", "its content changed")})
    with pytest.raises(StaleElementError, match="its content changed"):
        await att.click(REF, "left", 1)


@pytest.mark.asyncio
async def test_disabled_kind_maps_to_element_disabled_error() -> None:
    att = _attached({"click": BridgeError("disabled", "disabled")})
    with pytest.raises(ElementDisabledError) as e:
        await att.click(REF, "left", 1)
    assert e.value.element_id == 3


@pytest.mark.asyncio
async def test_restricted_kind_maps_to_restricted_error() -> None:
    att = _attached({"navigate": BridgeError("restricted", "about:config")})
    with pytest.raises(FirefoxRestrictedError, match="about: pages") as e:
        await att.goto("https://x/")
    assert "(about:config)" in str(e.value)


@pytest.mark.asyncio
async def test_click_returns_act_result() -> None:
    att = _attached({"click": {"mutations": 0, "urlChanged": False}})
    result = await att.click(REF, "right", 2)
    assert (result.mutations, result.url_changed) == (0, False)
    assert _fake(att).calls[-1] == (
        "click",
        {"tabId": 7, "target": REF.to_args(), "button": "right", "count": 2},
    )


@pytest.mark.asyncio
async def test_unshared_tab_gives_waiting_message() -> None:
    att = _attached()
    session = Session("default")
    _fake(att).emit({"event": "tabUnshared", "tabId": 7})
    att.apply_events(session)
    with pytest.raises(NoSharedTabError, match="No Firefox tab is shared"):
        att.active_tab()
    assert "no longer shared" in session.drain_notices()[0]
    assert att.take_forgotten() == [("firefox", 7)]


@pytest.mark.asyncio
async def test_no_tab_kind_drops_the_tab() -> None:
    att = _attached({"navigate": BridgeError("no_tab", "Tab 7 is not shared")})
    with pytest.raises(NoSharedTabError):
        await att.goto("https://x/")
    with pytest.raises(NoSharedTabError):
        att.active_tab()


@pytest.mark.asyncio
async def test_locate_unknown_id_raises_not_found() -> None:
    att = _attached()
    with pytest.raises(ElementNotFoundError):
        await att.locate(9, {})


@pytest.mark.asyncio
async def test_locate_verifies_the_element() -> None:
    att = _attached({"verify": BridgeError("stale", "it moved")})
    entry = {"_frame": 0, "_ref": "g1f0-3", "_fp": "fp", "_local": (0, 0, 10, 10)}
    with pytest.raises(StaleElementError, match="it moved"):
        await att.locate(3, {3: entry})


@pytest.mark.asyncio
async def test_navigated_tab_makes_old_ids_stale() -> None:
    before = {"url": "https://a/", "doc": "d1", "elements": [raw_element("g1f0-1", 5, 10)]}
    after = {
        "url": "https://b/",
        "doc": "d2",
        "elements": [raw_element("g2f0-1", 50, 60, doc="d2")],
    }
    att = _attached({"collect": before})
    som = SetOfMarks()
    await som.capture(att.active_tab(), Session("default"), "text")
    # The user navigated the shared tab: a new document, and the old element is gone.
    fake = _fake(att)
    fake.answers["collect"] = after
    fake.answers["verify"] = BridgeError("not_found", "")
    with pytest.raises(StaleElementError):
        await som.resolve(att.active_tab(), 1, att.locate)


@pytest.mark.asyncio
async def test_tabs_index_into_agent_tabs_only() -> None:
    att = _attached({}, 7, 12)
    await att.switch_tab(1)
    assert _fake(att).calls[-1] == ("tabs.activate", {"tabId": 12})
    assert att.active_tab().key == ("firefox", 12)


@pytest.mark.asyncio
async def test_switch_to_missing_index_is_refused() -> None:
    att = _attached()
    with pytest.raises(ValueError, match="No shared tab at index 4"):
        await att.switch_tab(4)


@pytest.mark.asyncio
async def test_popup_from_agent_tab_joins_agent_tabs() -> None:
    att = _attached()
    session = Session("default")
    _fake(att).emit({"event": "tabCreated", "tabId": 9, "openerTabId": 7, "url": "https://p/"})
    att.apply_events(session)
    assert [t["tabId"] for t in await att.list_tabs()] == [7, 9]
    assert session.drain_notices() == ["A new tab opened and was shared with the agent: https://p/"]


@pytest.mark.asyncio
async def test_tab_from_unshared_opener_is_ignored() -> None:
    att = _attached()
    _fake(att).emit({"event": "tabCreated", "tabId": 9, "openerTabId": 1, "url": "https://p/"})
    att.apply_events(Session("default"))
    assert [t["tabId"] for t in await att.list_tabs()] == [7]


@pytest.mark.asyncio
async def test_new_tab_becomes_the_active_agent_tab() -> None:
    att = _attached({"tabs.create": {"tabId": 30}})
    await att.new_tab("https://n/")
    assert att.active_tab().key == ("firefox", 30)
    assert _fake(att).calls[-1] == ("tabs.create", {"url": "https://n/"})


@pytest.mark.asyncio
async def test_close_tab_forgets_it() -> None:
    att = _attached({}, 7, 12)
    await att.close_tab(0)
    assert [t["tabId"] for t in await att.list_tabs()] == [12]
    assert att.take_forgotten() == [("firefox", 7)]


@pytest.mark.asyncio
async def test_settle_ignores_restricted_pages() -> None:
    att = _attached({"settle": BridgeError("restricted", "about:blank")})
    assert await att.settle(500) is True
    assert _fake(att).calls[-1] == ("settle", {"tabId": 7, "timeoutMs": 500})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answer", "settled"),
    [({"quiet": True}, True), ({"quiet": False}, False), (BridgeError("timeout", "slow"), False)],
)
async def test_settle_says_whether_the_tab_went_quiet(answer: Any, settled: bool) -> None:
    att = _attached({"settle": answer})
    assert await att.settle(200) is settled


@pytest.mark.asyncio
async def test_fill_reports_the_field_typed_into() -> None:
    att = _attached({"fill": {"kind": "custom", "mutations": 1, "password": True}})
    ref = ElementRef(3, 7, 0, "g1f0-3", None, (0, 0, 10, 10))
    assert await att.fill(ref, "hunter2") == FillResult("custom", password=True)
    att = _attached({"fill": {"kind": "fill", "mutations": 1}})
    assert await att.fill(ref, "x") == FillResult("fill", password=False)


@pytest.mark.asyncio
async def test_wait_for_is_one_request_with_its_own_timeout() -> None:
    att = _attached({"waitFor": {"met": False, "pending": ["selector"]}})
    pending = await att.wait_for(text="Saved", selector="#done", state="hidden", timeout_ms=30000)
    assert pending == ["selector"]
    assert _fake(att).calls[-1] == (
        "waitFor",
        {
            "tabId": 7,
            "text": "Saved",
            "selector": "#done",
            "state": "hidden",
            "networkIdle": False,
            "quietMs": 500,
            "timeoutMs": 30000,
        },
    )
    # Longer than the wait itself, so the bridge never cuts a wait short.
    assert (_fake(att).timeouts[-1] or 0) > 30


@pytest.mark.asyncio
async def test_wait_for_on_a_restricted_page() -> None:
    att = _attached({"waitFor": BridgeError("restricted", "about:reader?url=x")})
    with pytest.raises(FirefoxRestrictedError, match="about:reader"):
        await att.wait_for(network_idle=True, timeout_ms=1000)


@pytest.mark.asyncio
async def test_list_tabs_shows_current_titles_and_urls() -> None:
    fresh = [
        {"tabId": 9, "title": "Other", "url": "https://p/other", "active": False},
        {"tabId": 7, "title": "Inbox", "url": "https://a/inbox", "active": True},
        {"tabId": 44, "title": "Not shared", "url": "https://x/", "active": False},
    ]
    att = _attached({"tabs.list": {"tabs": fresh}})
    _fake(att).emit({"event": "tabCreated", "tabId": 9, "openerTabId": 7, "url": "about:blank"})
    att.apply_events(Session("default"))
    tabs = await att.list_tabs()
    assert [(t["tabId"], t["title"], t["url"]) for t in tabs] == [
        (7, "Inbox", "https://a/inbox"),
        (9, "Other", "https://p/other"),
    ]
    assert _fake(att).calls[-1] == ("tabs.list", {})
