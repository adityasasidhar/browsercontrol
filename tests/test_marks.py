"""Set of Marks drawing (marks.py): pure image work."""

from typing import Any

from PIL import Image

from browsercontrol.marks import draw_marks


def _elem(x: float, y: float, disabled: bool = False) -> dict[str, Any]:
    return {"x": x, "y": y, "width": 40, "height": 20, "disabled": disabled}


def test_draw_marks_without_elements_returns_image_unchanged() -> None:
    img = Image.new("RGB", (100, 100), "white")
    assert draw_marks(img, {}) is img


def test_draw_marks_paints_red_for_enabled_and_grey_for_disabled() -> None:
    img = draw_marks(
        Image.new("RGB", (200, 100), "white"), {1: _elem(10, 30), 2: _elem(110, 30, True)}
    )
    red, grey = img.getpixel((10, 40)), img.getpixel((110, 40))
    assert red[0] > red[1] and red[0] > red[2]  # outline is red
    assert grey[0] == grey[1] == grey[2] != 255  # outline is grey


def test_draw_marks_scales_boxes_to_image_pixels() -> None:
    img = draw_marks(Image.new("RGB", (200, 100), "white"), {1: _elem(40, 40)}, scale=0.5)
    # The box moved to (20, 20): its left edge is drawn there, not at x=40.
    assert img.getpixel((20, 25)) != (255, 255, 255)
    assert img.getpixel((60, 80)) == (255, 255, 255)
