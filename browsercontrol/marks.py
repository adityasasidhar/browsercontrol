"""Set of Marks drawing: the numbered boxes painted over a screenshot.

Pure image work with no browser state, kept out of ``browser.py`` so the manager only decides
*which* elements get a mark and owns the resulting element map. ``output.py`` decides how the
result is scaled, encoded and sent.

Every box is drawn before any label, so no box covers a number. Each label goes in the first
spot next to its box that leaves a gap to the labels already placed (``_label_spots``), so on a
dense page numbers don't run into each other, and "1" beside "12" never reads as "112".
"""

from collections.abc import Iterator
from functools import lru_cache
from operator import itemgetter
from typing import Any

from PIL import Image as PILImage
from PIL import ImageDraw, ImageFont

from browsercontrol.elements import ElementMap

# (left, top, right, bottom) in image pixels.
Rect = tuple[float, float, float, float]

RED = (255, 0, 0)
GREY = (128, 128, 128)
FILL_ALPHA = 60
# A box covering more of the image than this gets an outline but no fill, so a page-sized
# container (a focusable scroll region, say) doesn't tint everything inside it.
MAX_FILLED_SHARE = 0.25
# Minimum space between two labels, so neighbouring numbers stay apart.
LABEL_GAP = 2
# Placed labels are bucketed in square cells this size, so a placement checks only its neighbours.
_CELL = 64

# Module-level cached font (loaded once, reused across screenshots)
_cached_font: ImageFont.FreeTypeFont | ImageFont.ImageFont | None = None


def get_label_font() -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load and cache the label font for SoM overlays (loaded once per process)."""
    global _cached_font
    if _cached_font is not None:
        return _cached_font
    font_names = [
        "Arial.ttf",
        "arial.ttf",  # Windows/macOS
        "Helvetica.ttf",
        "helvetica.ttf",  # macOS
        "DejaVuSans-Bold.ttf",  # Linux
        "FreeSansBold.ttf",  # Linux
        "LiberationSans-Bold.ttf",  # Linux
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",  # Linux specific path
        "/System/Library/Fonts/Helvetica.ttc",  # macOS specific path
    ]
    for font_name in font_names:
        try:
            _cached_font = ImageFont.truetype(font_name, 14)
            return _cached_font
        except OSError:
            continue
    _cached_font = ImageFont.load_default()
    return _cached_font


def _box(elem: dict[str, Any], scale: float) -> Rect:
    """An element's box in image pixels."""
    x, y = max(0.0, elem["x"] * scale), max(0.0, elem["y"] * scale)
    x2, y2 = (elem["x"] + elem["width"]) * scale, (elem["y"] + elem["height"]) * scale
    return x, y, x2, y2


def _share(box: Rect, width: int, height: int) -> float:
    """How much of the image a box covers, from 0 to 1."""
    x, y, x2, y2 = box
    return max(0.0, min(x2, width) - x) * max(0.0, min(y2, height) - y) / (width * height)


@lru_cache(maxsize=4096)
def _label_size(label: str) -> tuple[float, float]:
    """A label's width and height with its padding. Cached: every screenshot repeats the IDs."""
    left, top, right, bottom = get_label_font().getbbox(label)
    return right - left + 6, bottom - top + 4


def _label_spots(box: Rect, w: float, h: float) -> list[Rect]:
    """Where a ``w`` x ``h`` label may go, best first. Every spot touches the box."""
    x, y, x2, y2 = box
    return [
        (x, y - h - 2, x + w, y - 2),  # above, at the left edge: the usual spot
        (x, y, x + w, y + h),  # inside, top left
        (x2 - w, y - h - 2, x2, y - 2),  # above, at the right edge
        (x2 - w, y, x2, y + h),  # inside, top right
        (x - w - 2, y, x - 2, y + h),  # left of the box
        (x, y2 + 2, x + w, y2 + h + 2),  # below, at the left edge
    ]


def _clamp(rect: Rect, width: int, height: int) -> Rect:
    """Shift a label into the image, keeping its size."""
    left, top, right, bottom = rect
    dx = max(0.0, -left) - max(0.0, right - width)
    dy = max(0.0, -top) - max(0.0, bottom - height)
    return left + dx, top + dy, right + dx, bottom + dy


class _Placed:
    """Labels placed so far, bucketed by grid cell."""

    def __init__(self) -> None:
        self._cells: dict[tuple[int, int], list[Rect]] = {}

    @staticmethod
    def _keys(rect: Rect) -> Iterator[tuple[int, int]]:
        left, top, right, bottom = rect
        for cx in range(int((left - LABEL_GAP) // _CELL), int((right + LABEL_GAP) // _CELL) + 1):
            for cy in range(
                int((top - LABEL_GAP) // _CELL), int((bottom + LABEL_GAP) // _CELL) + 1
            ):
                yield cx, cy

    def crowds(self, rect: Rect) -> bool:
        """Whether ``rect`` overlaps a placed label or comes closer than ``LABEL_GAP``."""
        left, top, right, bottom = rect
        return any(
            left < o[2] + LABEL_GAP
            and o[0] < right + LABEL_GAP
            and top < o[3] + LABEL_GAP
            and o[1] < bottom + LABEL_GAP
            for key in self._keys(rect)
            for o in self._cells.get(key, ())
        )

    def add(self, rect: Rect) -> None:
        for key in self._keys(rect):
            self._cells.setdefault(key, []).append(rect)


def place_labels(
    boxes: list[Rect], sizes: list[tuple[float, float]], width: int, height: int
) -> list[Rect]:
    """Choose each label's rectangle, in element order.

    A label takes the first of its spots that stays clear of every label placed before it.
    When none does, it takes the usual spot anyway: a crowded number beats a missing one.
    """
    placed = _Placed()
    rects = []
    for box, (w, h) in zip(boxes, sizes, strict=True):
        spots = [_clamp(spot, width, height) for spot in _label_spots(box, w, h)]
        rect = next((spot for spot in spots if not placed.crowds(spot)), spots[0])
        placed.add(rect)
        rects.append(rect)
    return rects


def draw_marks(img: PILImage.Image, elem_map: ElementMap, scale: float = 1.0) -> PILImage.Image:
    """Draw a numbered box for each element of ``elem_map`` and return the image.

    ``scale`` converts page pixels to image pixels, so marks drawn after a downscale stay legible.
    Disabled elements are drawn grey instead of red.
    """
    if not elem_map:
        return img
    img = img.convert("RGBA") if img.mode not in ("RGB", "RGBA") else img
    draw = ImageDraw.Draw(img, "RGBA")
    font = get_label_font()
    labels = [str(element_id) for element_id in elem_map]
    boxes = [_box(elem, scale) for elem in elem_map.values()]
    colors = [GREY if elem.get("disabled") else RED for elem in elem_map.values()]

    # Biggest first, so a box inside a bigger one is drawn on top of it.
    shares = [_share(box, *img.size) for box in boxes]
    by_size = sorted(zip(shares, boxes, colors, strict=True), key=itemgetter(0), reverse=True)
    for share, box, color in by_size:
        fill = (*color, FILL_ALPHA) if share <= MAX_FILLED_SHARE else None
        draw.rectangle(box, outline=color, width=2, fill=fill)

    rects = place_labels(boxes, [_label_size(label) for label in labels], *img.size)
    for rect, label, color in zip(rects, labels, colors, strict=True):
        draw.rectangle(rect, fill=color)
        draw.text((rect[0] + 3, rect[1] + 2), label, fill="white", font=font)
    return img
