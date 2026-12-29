"""Set of Marks state, independent of the browser engine.

Each tab gets an element map (stable ID -> element) and an ``IdRegistry`` that
keeps an element's number while it stays on the page (``stable_ids.py``). The
engine-specific parts (collecting elements, taking the screenshot, finding an
element again) come from a ``TabHandle``: a Playwright page or a Firefox tab
reached through the extension. Maps are keyed by the handle's ``key``, so an ID
from one tab never resolves against another.
"""

import logging
from collections.abc import Awaitable, Callable, Hashable
from typing import Any, Protocol, TypeVar

from browsercontrol.config import config
from browsercontrol.elements import ElementError, ElementMap, StaleElementError
from browsercontrol.output import render as default_render
from browsercontrol.output import wants_image
from browsercontrol.page_text import new_lines
from browsercontrol.session import Session
from browsercontrol.stable_ids import IdRegistry

logger = logging.getLogger(__name__)

T = TypeVar("T")

NEW_NUMBERING = "the page changed and the new IDs have not been shown yet"


class TabHandle(Protocol):
    """One tab of some browser engine, as Set of Marks needs it."""

    @property
    def key(self) -> Hashable:
        """Identifies the tab across calls (a Page for Playwright, ("firefox", id) for Firefox)."""
        ...

    @property
    def url(self) -> str: ...

    def is_closed(self) -> bool: ...

    async def collect(self, generation: int) -> tuple[list[dict[str, Any]], str | None]:
        """Visible controls in main-viewport coordinates, plus the main document token."""
        ...

    async def text(self) -> list[str]:
        """Lines of visible text that no numbered element shows (page_text.py)."""
        ...

    async def capture(self) -> bytes:
        """A viewport PNG in CSS pixels, with the pointer overlay hidden."""
        ...


def _alive(key: Hashable) -> bool:
    """False for a key that is a closed page; other keys are dropped with ``forget``."""
    is_closed = getattr(key, "is_closed", None)
    return not (callable(is_closed) and is_closed())


class SetOfMarks:
    """Element maps and stable-ID registries for every tab, keyed by the tab handle's key."""

    def __init__(self) -> None:
        self.element_maps: dict[Hashable, ElementMap] = {}
        self.registries: dict[Hashable, IdRegistry] = {}
        # Visible text per tab: all of it at the last result, and what was new then (with
        # whether the page was shown for the first time).
        self.texts: dict[Hashable, list[str]] = {}
        self.new_text: dict[Hashable, tuple[list[str], bool]] = {}
        # Makes each collection's data-bc-id values unique.
        self.generation = 0

    def next_generation(self) -> int:
        self.generation += 1
        return self.generation

    def registry(self, tab: TabHandle) -> IdRegistry:
        self.registries = {k: r for k, r in self.registries.items() if _alive(k)}
        return self.registries.setdefault(tab.key, IdRegistry())

    def element_map(self, tab: TabHandle) -> ElementMap:
        return self.element_maps.get(tab.key, {})

    def shown_map(self, tab: TabHandle) -> ElementMap:
        """The map last shown to the agent with a screenshot or summary."""
        registry = self.registries.get(tab.key)
        return (registry.shown or {}) if registry is not None else {}

    async def refresh(self, tab: TabHandle) -> ElementMap:
        """Re-collect the tab's elements, keeping stable IDs, without a screenshot."""
        elements, main_doc = await tab.collect(self.next_generation())
        # Reading order (rows top to bottom, then left to right): new elements are
        # numbered in it, and the element list reads like the page.
        elements.sort(key=lambda e: (round(e["y"] / 10), e["x"]))
        new_map = self.registry(tab).assign(elements, tab.url, main_doc)
        self.element_maps = {k: m for k, m in self.element_maps.items() if _alive(k)}
        self.element_maps[tab.key] = new_map
        return new_map

    async def capture(
        self,
        tab: TabHandle,
        session: Session,
        mode: str,
        force_image: bool = False,
        render: Callable[..., tuple[bytes, float]] = default_render,
    ) -> tuple[bytes, ElementMap]:
        """Collect the tab's elements and, when ``mode`` wants one, the marked screenshot.

        Returns the encoded image (empty bytes when no image is due) and the new
        element map. ``force_image`` always takes the image.
        """
        registry = self.registry(tab)
        previous, previous_url = registry.shown, registry.url
        new_map = await self.refresh(tab)
        revision = registry.revision
        url = tab.url
        mode = "image" if force_image else mode
        # An explicit screenshot repeats the text: the agent asked to see the page again.
        fresh = force_image or revision != registry.shown_revision or previous_url is None
        await self._read_text(tab, fresh, mode)
        # After a renumbering (a new document) the old map says nothing about this one.
        send = wants_image(
            mode,
            None if revision != registry.shown_revision else previous,
            new_map,
            previous_url,
            url,
        )
        if not send:
            registry.shown, registry.url = new_map, url
            registry.shown_revision = revision
            logger.debug(f"Collected {len(new_map)} elements without a screenshot ({mode})")
            return b"", new_map

        screenshot_bytes = await tab.capture()
        data, session.image_scale = render(
            screenshot_bytes,
            new_map,
            image_format=config.image_format,
            quality=config.image_quality,
            max_width=config.image_max_width,
        )
        # Only now is this the diff baseline, so a failed capture is retried with an image.
        registry.shown, registry.url = new_map, url
        registry.shown_revision = revision
        logger.debug(f"Captured screenshot with {len(new_map)} elements")
        return data, new_map

    async def _read_text(self, tab: TabHandle, fresh: bool, mode: str) -> None:
        """Note which of the tab's visible text the agent has not been given yet."""
        if mode == "none":
            self.new_text.pop(tab.key, None)
            return
        text = await tab.text()
        previous = None if fresh else self.texts.get(tab.key)
        self.texts = {k: t for k, t in self.texts.items() if _alive(k)}
        self.new_text = {k: t for k, t in self.new_text.items() if _alive(k)}
        self.texts[tab.key] = text
        self.new_text[tab.key] = (new_lines(previous, text), previous is None)

    async def resolve(
        self,
        tab: TabHandle,
        element_id: int,
        locate: Callable[[int, ElementMap], Awaitable[T]],
    ) -> T:
        """Resolve an element ID with ``locate``, looking it up once more in a fresh collection.

        IDs are stable, so when the element moved, was re-rendered, or the page
        changed since the last screenshot, the same element is used if it is still
        there. Raises ElementNotFoundError or StaleElementError (both ElementError).
        """
        registry = self.registries.get(tab.key)
        if registry is not None and registry.revision != registry.shown_revision:
            raise StaleElementError(element_id, NEW_NUMBERING)
        try:
            return await locate(element_id, self.element_map(tab))
        except ElementError:
            refreshed = await self.refresh(tab)
            registry = self.registry(tab)
            if registry.revision != registry.shown_revision:
                raise StaleElementError(element_id, NEW_NUMBERING) from None
            if element_id not in refreshed:
                if 0 < element_id < registry.next_id:
                    # An ID this tab handed out earlier: the element left.
                    raise StaleElementError(
                        element_id, "it is no longer on the page, or not in view"
                    ) from None
                raise
        logger.debug(f"Element {element_id} re-resolved after the page changed")
        return await locate(element_id, refreshed)

    def forget(self, key: Hashable) -> None:
        self.element_maps.pop(key, None)
        self.registries.pop(key, None)
        self.texts.pop(key, None)
        self.new_text.pop(key, None)

    def clear(self) -> None:
        self.element_maps.clear()
        self.registries.clear()
        self.texts.clear()
        self.new_text.clear()
