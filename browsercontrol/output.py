"""What a tool result carries back to the agent: the annotated image and how much of it.

Holds the Set of Marks drawing, image encoding (format, quality, downscaling), and
the response-mode decision of whether a result needs an image at all. Images are the
expensive part of every tool result, so the agent can trade them for text.
"""

import logging
from collections import Counter
from io import BytesIO
from typing import Any

from PIL import Image as PILImage
from PIL import ImageDraw, ImageFont

from browsercontrol.config import IMAGE_FORMATS, RESPONSE_MODES  # noqa: F401 (re-exported)

logger = logging.getLogger(__name__)


# Response modes (config.RESPONSE_MODES):
# image: annotated screenshot plus element list (the default).
# text: element list only, no image.
# diff: an image only when the page changed a lot; otherwise the element list with changes marked.
# none: no image and no element list, just a count; call screenshot() to look.

# In diff mode, a new image is sent once this share of elements appeared or disappeared.
DIFF_IMAGE_THRESHOLD = 0.5

ElementMap = dict[int, dict[str, Any]]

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


def draw_mark(
    draw: ImageDraw.ImageDraw,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    element_id: int,
    elem: dict[str, Any],
    scale: float = 1.0,
) -> None:
    """Draw one numbered box, in image pixels. Disabled elements are drawn grey instead of red."""
    x, y = max(0.0, elem["x"] * scale), max(0.0, elem["y"] * scale)
    x2, y2 = (elem["x"] + elem["width"]) * scale, (elem["y"] + elem["height"]) * scale
    color = (128, 128, 128) if elem.get("disabled") else (255, 0, 0)

    draw.rectangle([x, y, x2, y2], outline=color, width=2, fill=(*color, 60))

    label = str(element_id)
    label_bbox = draw.textbbox((0, 0), label, font=font)
    label_w = label_bbox[2] - label_bbox[0] + 6
    label_h = label_bbox[3] - label_bbox[1] + 4
    label_y = max(0.0, y - label_h - 2)

    draw.rectangle([x, label_y, x + label_w, label_y + label_h], fill=color)
    draw.text((x + 3, label_y + 2), label, fill="white", font=font)


def downscale(img: PILImage.Image, max_width: int) -> tuple[PILImage.Image, float]:
    """Shrink an image to at most ``max_width`` pixels wide. Returns it and the scale applied."""
    if max_width <= 0 or img.width <= max_width:
        return img, 1.0
    scale = max_width / img.width
    size = (max_width, max(1, round(img.height * scale)))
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
    img, scale = downscale(PILImage.open(BytesIO(screenshot_png)), max_width)
    if elem_map:
        img = img.convert("RGBA") if img.mode not in ("RGB", "RGBA") else img
        draw = ImageDraw.Draw(img, "RGBA")
        font = get_label_font()
        for element_id, elem in elem_map.items():
            draw_mark(draw, font, element_id, elem, scale)
    return encode(img, image_format, quality), scale


def element_key(elem: dict[str, Any]) -> tuple[str, str, str]:
    """What an element is, independent of its ID and position: tag, type, and text."""
    text = " ".join((elem.get("text") or "").split())[:40]
    return (str(elem.get("tag", "")), str(elem.get("type", "")), text)


def diff_elements(previous: ElementMap, current: ElementMap) -> tuple[set[int], list[str]]:
    """Compare two element maps by what the elements are, not by their IDs.

    Returns the IDs in ``current`` that are new, and a description of each
    element of ``previous`` that is gone. Repeated elements (ten "Delete"
    buttons) are matched by count.
    """
    remaining = Counter(element_key(e) for e in previous.values())
    added: set[int] = set()
    for element_id, elem in current.items():
        key = element_key(elem)
        if remaining[key] > 0:
            remaining[key] -= 1
        else:
            added.add(element_id)
    removed = []
    for (tag, elem_type, text), count in remaining.items():
        label = f"{tag}[{elem_type}]" if elem_type and elem_type != tag else tag
        removed.extend([f"{label} - {text}" if text else label] * count)
    return added, removed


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
    if mode != "diff":
        return False
    if previous is None or previous_url != url:
        return True
    added, removed = diff_elements(previous, current)
    changed = len(added) + len(removed)
    return changed > DIFF_IMAGE_THRESHOLD * max(len(previous), len(current), 1)
