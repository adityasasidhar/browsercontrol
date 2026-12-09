"""Stable element IDs: an element keeps its number while it stays on the page."""

from typing import Any

from browsercontrol.stable_ids import MAX_REMEMBERED, IdRegistry

FRAME = object()


def _el(
    key: str | None, fp: str, path: str = "", frame: object = FRAME, doc: str | None = None
) -> dict[str, Any]:
    return {
        "_key": key,
        "_fp": fp,
        "_path": path or f"p/{fp}",
        "_frame": frame,
        "_doc": doc,
        "text": fp,
    }


def _texts(elem_map: dict[int, dict[str, Any]]) -> dict[int, str]:
    return {eid: e["text"] for eid, e in elem_map.items()}


def test_first_collection_numbers_from_one() -> None:
    reg = IdRegistry()
    assert list(reg.assign([_el("a", "A"), _el("b", "B")])) == [1, 2]


def test_same_nodes_keep_their_ids_in_any_order() -> None:
    reg = IdRegistry()
    reg.assign([_el("a", "A"), _el("b", "B")])
    assert _texts(reg.assign([_el("b", "B"), _el("a", "A")])) == {2: "B", 1: "A"}


def test_new_elements_get_new_numbers_without_renumbering_others() -> None:
    reg = IdRegistry()
    reg.assign([_el("a", "A"), _el("b", "B")])
    elem_map = reg.assign([_el("new", "N"), _el("a", "A"), _el("b", "B")])
    assert _texts(elem_map) == {3: "N", 1: "A", 2: "B"}


def test_gone_ids_are_not_reused() -> None:
    reg = IdRegistry()
    reg.assign([_el("a", "A"), _el("b", "B")])
    assert _texts(reg.assign([_el("b", "B"), _el("c", "C")])) == {2: "B", 3: "C"}


def test_re_rendered_node_keeps_its_id_by_fingerprint_and_path() -> None:
    reg = IdRegistry()
    reg.assign([_el("a", "A", "body/button:0"), _el("b", "B", "body/button:1")])
    # A framework replaced both nodes: new keys, same content and place.
    elem_map = reg.assign([_el("x", "A", "body/button:0"), _el("y", "B", "body/button:1")])
    assert _texts(elem_map) == {1: "A", 2: "B"}
    assert reg.revision == 0


def test_recycled_node_with_new_content_is_a_new_element() -> None:
    reg = IdRegistry()
    reg.assign([_el("a", "A"), _el("b", "B")])
    assert _texts(reg.assign([_el("a", "Z"), _el("b", "B")])) == {3: "Z", 2: "B"}


def test_element_that_comes_back_gets_its_id_again() -> None:
    reg = IdRegistry()
    reg.assign([_el("a", "A"), _el("b", "B")])
    reg.assign([_el("b", "B")])  # A scrolled out of view
    assert _texts(reg.assign([_el("a", "A"), _el("b", "B")])) == {1: "A", 2: "B"}


def test_new_document_restarts_numbering() -> None:
    reg = IdRegistry()
    reg.assign([_el("a", "A", doc="d1"), _el("b", "B", doc="d1")], "https://x/1", "d1")
    # A reload: new document, even though the elements look the same.
    elem_map = reg.assign([_el("b2", "B", doc="d2"), _el("c", "C", doc="d2")], "https://x/1", "d2")
    assert _texts(elem_map) == {1: "B", 2: "C"}
    assert reg.revision == 1


def test_route_change_with_nothing_in_common_restarts_numbering() -> None:
    reg = IdRegistry()
    reg.assign([_el("a", "A", doc="d1")], "https://x/#/inbox")
    elem_map = reg.assign([_el("c", "C", doc="d1")], "https://x/#/settings")
    assert _texts(elem_map) == {1: "C"}
    assert reg.revision == 1


def test_scrolling_to_all_new_elements_keeps_counting() -> None:
    """Same document and URL: no number may name two elements of one page."""
    reg = IdRegistry()
    reg.assign([_el("a", "A", doc="d1"), _el("b", "B", doc="d1")], "https://x/")
    middle = reg.assign([_el("far", "F", doc="d1")], "https://x/")
    assert _texts(middle) == {3: "F"}
    assert reg.revision == 0
    back = reg.assign([_el("a", "A", doc="d1"), _el("b", "B", doc="d1")], "https://x/")
    assert _texts(back) == {1: "A", 2: "B"}


def test_iframe_reload_does_not_restart_numbering() -> None:
    reg = IdRegistry()
    reg.assign([_el("a", "A", doc="main"), _el("i", "I", doc="frame1")], "https://x/", "main")
    elem_map = reg.assign([_el("j", "I", doc="frame2")], "https://x/", "main")
    assert _texts(elem_map) == {3: "I"}
    assert reg.revision == 0


def test_clone_with_copied_key_does_not_steal_the_id() -> None:
    reg = IdRegistry()
    reg.assign([_el("a", "A", "body/a:0")])
    # The page cloned A; the collector gives a duplicate key to the copy only, but
    # even a duplicate reaching the registry must leave the original its number.
    elem_map = reg.assign([_el("a", "A", "body/a:0"), _el("a", "A", "body/a:1")])
    assert elem_map[1]["_path"] == "body/a:0"
    assert elem_map[2]["_path"] == "body/a:1"


def test_elements_without_identity_are_not_matched_by_fallback() -> None:
    reg = IdRegistry()
    reg.assign([{"_key": None, "text": "x"}, {"_key": "k", "_fp": "K", "text": "k"}])
    elem_map = reg.assign([{"_key": None, "text": "y"}, {"_key": "k", "_fp": "K", "text": "k"}])
    assert _texts(elem_map) == {3: "y", 2: "k"}


def test_memory_is_bounded() -> None:
    reg = IdRegistry()
    for i in range(MAX_REMEMBERED + 50):
        reg.assign([_el("keep", "K"), _el(f"n{i}", f"N{i}")])
    assert len(reg.owners) <= MAX_REMEMBERED
    assert 1 in reg.owners  # the live element is never forgotten
