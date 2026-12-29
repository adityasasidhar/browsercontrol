"""Engine-neutral Set of Marks numbering over a tab handle (som.py)."""

from typing import Any

import pytest

from browsercontrol.elements import ElementMap, StaleElementError
from browsercontrol.session import Session
from browsercontrol.som import SetOfMarks


def _elem(x: float, y: float, ref: str) -> dict[str, Any]:
    return {
        "tag": "button",
        "text": ref,
        "x": x,
        "y": y,
        "width": 20,
        "height": 10,
        "_ref": ref,
        "_fp": ref,
        "_key": ref,
        "_path": ref,
        "_doc": "doc",
        "_frame": 0,
    }


class FakeTab:
    """A tab handle with scripted elements that counts collections and captures."""

    def __init__(self, key: str, elements: list[dict[str, Any]]) -> None:
        self._key = key
        self.elements = elements
        self.collects = 0
        self.captures = 0

    @property
    def key(self) -> str:
        return self._key

    @property
    def url(self) -> str:
        return "https://example.com/"

    def is_closed(self) -> bool:
        return False

    async def collect(self, generation: int) -> tuple[list[dict[str, Any]], str | None]:
        self.collects += 1
        return [dict(e) for e in self.elements], "doc"

    async def text(self) -> list[str]:
        return []

    async def capture(self) -> bytes:
        self.captures += 1
        return b"png"


@pytest.mark.asyncio
async def test_refresh_numbers_in_reading_order() -> None:
    som = SetOfMarks()
    tab = FakeTab("t1", [_elem(10, 50, "a"), _elem(90, 10, "b"), _elem(5, 10, "c")])
    new_map = await som.refresh(tab)
    assert [m["x"] for m in new_map.values()] == [5, 90, 10]


@pytest.mark.asyncio
async def test_capture_skips_image_in_none_mode() -> None:
    som = SetOfMarks()
    tab = FakeTab("t1", [_elem(5, 10, "a")])
    data, new_map = await som.capture(tab, Session("default"), "none", force_image=False)
    assert data == b"" and tab.captures == 0
    assert list(new_map) == [1]


@pytest.mark.asyncio
async def test_resolve_recollects_once_then_stale() -> None:
    som = SetOfMarks()
    tab = FakeTab("t1", [_elem(5, 10, "a")])
    await som.capture(tab, Session("default"), "text", force_image=False)

    async def failing_locate(element_id: int, elem_map: ElementMap) -> object:
        raise StaleElementError(element_id, "it moved")

    with pytest.raises(StaleElementError):
        await som.resolve(tab, 1, failing_locate)
    assert tab.collects == 2  # the screenshot's collection + one refresh


@pytest.mark.asyncio
async def test_maps_are_kept_per_tab_key() -> None:
    som = SetOfMarks()
    await som.refresh(FakeTab("a", [_elem(5, 10, "x")]))
    await som.refresh(FakeTab("b", [_elem(5, 10, "y")]))
    assert set(som.element_maps) == {"a", "b"}
