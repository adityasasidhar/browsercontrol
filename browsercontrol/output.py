"""What a tool result carries back to the agent: the annotated image and how much of it.

Holds image encoding (format, quality, downscaling) and the
response-mode decision of whether a result needs an image at all. Images are the
expensive part of every tool result, so the agent can trade them for text.
"""

import logging
from io import BytesIO
from typing import Any

from PIL import Image as PILImage

from browsercontrol.config import IMAGE_FORMATS, RESPONSE_MODES  # noqa: F401 (re-exported)
from browsercontrol.elements import ElementMap
from browsercontrol.marks import draw_marks

logger = logging.getLogger(__name__)


# Response modes (config.RESPONSE_MODES):
# image: annotated screenshot plus element list (the default).
# text: element list only, no image.
# diff: an image only when the page changed a lot; otherwise the element list with changes marked.
# none: no image and no element list, just a count; call screenshot() to look.
#
# "changed" is not a mode an agent can choose. Tools that read the page rather than act on
# it use it in place of "image", to skip a screenshot identical to the last one.

# In diff mode, a new image is sent once this share of elements appeared or disappeared.
DIFF_IMAGE_THRESHOLD = 0.5


# The longest side each lossy format can encode. A full-page screenshot of a long page
# can exceed it, so it is shrunk to fit instead of failing to encode.
MAX_SIDE = {"webp": 16383, "jpeg": 65535}


def downscale(
    img: PILImage.Image, max_width: int, max_side: int = 0
) -> tuple[PILImage.Image, float]:
    """Shrink an image to at most ``max_width`` pixels wide and ``max_side`` on its longer side.

    Either limit is off when 0. Returns the image and the scale applied.
    """
    scale = 1.0
    if max_width > 0 and img.width > max_width:
        scale = max_width / img.width
    if max_side > 0 and max(img.size) * scale > max_side:
        scale = max_side / max(img.size)
    if scale == 1.0:
        return img, 1.0
    size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
    return img.resize(size, PILImage.Resampling.LANCZOS), scale


def encode(img: PILImage.Image, image_format: str, quality: int) -> bytes:
    """Encode an image as png, jpeg, or webp."""
    output = BytesIO()
    if image_format == "png":
        img.save(output, format="PNG", optimize=True)
    else:
        # JPEG has no alpha channel; WebP keeps one but RGB is smaller for screenshots.
        img.convert("RGB").save(output, format=image_format.upper(), quality=quality)
    return output.getvalue()


def render(
    screenshot_png: bytes,
    elem_map: ElementMap,
    *,
    image_format: str,
    quality: int,
    max_width: int,
) -> tuple[bytes, float]:
    """Downscale a screenshot, draw its marks, and encode it.

    Marks are drawn after downscaling so the labels keep a legible size. Returns
    the encoded image and the scale from page pixels to image pixels.
    """
    img, scale = downscale(
        PILImage.open(BytesIO(screenshot_png)), max_width, MAX_SIDE.get(image_format, 0)
    )
    img = draw_marks(img, elem_map, scale)
    return encode(img, image_format, quality), scale


def element_label(elem: dict[str, Any]) -> str:
    """One-line description of an element: tag, input type, disabled state, and text."""
    tag = elem.get("tag", "unknown")
    elem_type = elem.get("type", "")
    # Show the input type so checkboxes, radios and file inputs are
    # distinguishable instead of all rendering as a bare "input".
    label = f"{tag}[{elem_type}]" if elem_type and elem_type != tag else str(tag)
    if elem.get("disabled"):
        label += " (disabled)"
    # Collapse whitespace so multi-line text (e.g. a <select>'s options)
    # cannot break the one-line-per-element format.
    text = " ".join((elem.get("text") or "").split())[:40]
    if text:
        return f"{label} - {text}"
    # An icon or a bare field: its id or class is the only name it has.
    if elem.get("id"):
        return f"{label} #{str(elem['id'])[:30]}"
    classes = str(elem.get("className") or "").split()
    return f"{label} .{'.'.join(classes)[:30]}" if classes else label


def diff_elements(previous: ElementMap, current: ElementMap) -> tuple[set[int], list[str]]:
    """Compare two element maps of one tab by their stable IDs.

    Returns the IDs in ``current`` that are new, and a ``[id] label`` line for
    each element of ``previous`` that is gone.
    """
    added = set(current) - set(previous)
    removed = [f"[{eid}] {element_label(e)}" for eid, e in previous.items() if eid not in current]
    return added, removed


def _looks(elem_map: ElementMap) -> dict[int, tuple[Any, ...]]:
    """What the screenshot shows of each element: its label and its box."""
    return {
        eid: (element_label(e), *(round(e.get(k) or 0) for k in ("x", "y", "width", "height")))
        for eid, e in elem_map.items()
    }


def wants_image(
    mode: str,
    previous: ElementMap | None,
    current: ElementMap,
    previous_url: str | None,
    url: str,
) -> bool:
    """Whether a result in ``mode`` should carry a new screenshot."""
    if mode == "image":
        return True
    if mode == "changed":
        return previous is None or previous_url != url or _looks(previous) != _looks(current)
    if mode != "diff":
        return False
    if previous is None or previous_url != url:
        return True
    added, removed = diff_elements(previous, current)
    changed = len(added) + len(removed)
    return changed > DIFF_IMAGE_THRESHOLD * max(len(previous), len(current), 1)
