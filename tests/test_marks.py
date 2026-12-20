"""Set of Marks drawing (marks.py): pure image work."""

from typing import Any

from PIL import Image

from browsercontrol.marks import LABEL_GAP, draw_marks, place_labels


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


def _overlap(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def test_neighbouring_labels_do_not_overlap() -> None:
    # Two links side by side, as in a row of a dense page: both usual spots would collide.
    boxes = [(100.0, 50.0, 110.0, 60.0), (108.0, 50.0, 160.0, 60.0)]
    rects = place_labels(boxes, [(20.0, 18.0), (26.0, 18.0)], 400, 200)
    assert rects[0] == (100.0, 30.0, 120.0, 48.0)  # the first keeps the usual spot, above
    assert not _overlap(rects[0], rects[1])
    gap = max(rects[1][0] - rects[0][2], rects[0][0] - rects[1][2], rects[1][1] - rects[0][3])
    assert gap >= LABEL_GAP  # "1" beside "12" must not read as "112"


def test_every_label_touches_its_box() -> None:
    boxes = [(100.0 + 4 * i, 50.0, 140.0 + 4 * i, 70.0) for i in range(4)]
    rects = place_labels(boxes, [(20.0, 18.0)] * 4, 400, 200)
    for (x, y, x2, y2), (left, top, right, bottom) in zip(boxes, rects, strict=True):
        # Within 2 px of the box on every side: next to it, never somewhere else.
        assert left <= x2 + 2 and right >= x - 2 and top <= y2 + 2 and bottom >= y - 2


def test_labels_stay_inside_the_image() -> None:
    boxes = [(0.0, 0.0, 30.0, 20.0), (390.0, 190.0, 400.0, 200.0)]
    for left, top, right, bottom in place_labels(boxes, [(20.0, 18.0)] * 2, 400, 200):
        assert left >= 0 and right <= 400 and top >= 0 and bottom <= 200


def test_a_crowded_label_still_gets_drawn() -> None:
    # Ten elements on the same spot: once every spot is taken, the label takes the usual one.
    boxes = [(100.0, 50.0, 140.0, 70.0)] * 10
    rects = place_labels(boxes, [(20.0, 18.0)] * 10, 400, 200)
    assert len(rects) == 10
    assert rects[-1] == (100.0, 30.0, 120.0, 48.0)


def test_labels_are_drawn_over_every_box() -> None:
    # Element 1's label sits above its box, at y 20 to 38. Element 2's grey box starts at y 30,
    # so its outline and tint cross that label unless every label is drawn after every box.
    img = draw_marks(
        Image.new("RGB", (200, 100), "white"),
        {
            1: {"x": 10, "y": 40, "width": 60, "height": 20},
            2: {"x": 0, "y": 30, "width": 150, "height": 40, "disabled": True},
        },
    )
    assert img.getpixel((11, 31)) == (255, 0, 0)  # not the grey outline
    assert img.getpixel((11, 35)) == (255, 0, 0)  # not tinted grey


def test_a_page_sized_box_is_outlined_without_a_tint() -> None:
    img = draw_marks(
        Image.new("RGB", (200, 100), "white"),
        {1: {"x": 0, "y": 0, "width": 200, "height": 100}, 2: _elem(120, 60)},
    )
    assert img.getpixel((100, 70)) == (255, 255, 255)  # inside the big box: untinted
    assert img.getpixel((0, 50)) == (255, 0, 0)  # its outline is still drawn
    inside_small = img.getpixel((140, 75))
    assert inside_small != (255, 255, 255) and inside_small[0] == 255  # small boxes keep their tint
