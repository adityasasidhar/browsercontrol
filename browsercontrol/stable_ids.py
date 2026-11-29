"""Stable Set of Marks IDs: an element keeps its number while it stays on the page.

Each collection tags elements with a persistent ``data-bc-key`` the first time it
sees them (``elements.py``). An element gets its old ID back when:

1. its DOM node is still there (same key) and still shows the same content
   (same fingerprint), or
2. a framework re-rendered it as a new node with the same frame, fingerprint, and
   DOM path, which is the same element as far as the agent can tell.

Anything else gets the next unused number. Numbering restarts at 1 on a new
document (every collected frame's document token is new), or when the URL changed
and nothing matched (a single-page app's route change), so IDs stay small. It
never restarts on a scroll: a view of all-new elements in the same document keeps
counting up, so no number ever names two elements of one page.
"""

from dataclasses import dataclass, field
from typing import Any

ElementMap = dict[int, dict[str, Any]]

# IDs remembered for elements that left the page, so one that comes back
# (scrolled out and in, re-rendered) gets its number again. Oldest go first.
MAX_REMEMBERED = 5000

PrintKey = tuple[Any, str, str]


def print_key(elem: dict[str, Any]) -> PrintKey:
    """What identifies an element across re-renders: its frame, fingerprint, and DOM path."""
    return (elem.get("_frame"), str(elem.get("_fp") or ""), str(elem.get("_path") or ""))


@dataclass
class IdRegistry:
    """The ID assignments of one tab."""

    next_id: int = 1
    by_key: dict[str, int] = field(default_factory=dict)
    by_print: dict[PrintKey, int] = field(default_factory=dict)
    # id -> (node key, print key) of the element it was last given to.
    owners: dict[int, tuple[str | None, PrintKey]] = field(default_factory=dict)
    # URL at the last screenshot and the map shown with it, for the diff response mode.
    url: str | None = None
    shown: ElementMap | None = None
    # Whether the last assign() restarted the numbering.
    was_reset: bool = False
    # Document tokens seen since the last restart, and the URL of the last assign().
    docs: set[str] = field(default_factory=set)
    assigned_url: str | None = None

    def reset(self) -> None:
        self.next_id = 1
        self.by_key.clear()
        self.by_print.clear()
        self.owners.clear()
        self.docs.clear()

    def _match(self, elements: list[dict[str, Any]]) -> list[int | None]:
        """The remembered ID for each element, or None where it is new."""
        used: set[int] = set()
        ids: list[int | None] = [None] * len(elements)
        # Node identity first, so a re-rendered twin never steals a live node's number.
        for i, elem in enumerate(elements):
            key = elem.get("_key")
            eid = self.by_key.get(key) if key else None
            if eid is None or eid in used:
                continue
            owner = self.owners.get(eid)
            # Same node, different content: a recycled node is a different element.
            if owner is not None and owner[1][1] == print_key(elem)[1]:
                ids[i] = eid
                used.add(eid)
        for i, elem in enumerate(elements):
            pkey = print_key(elem)
            if ids[i] is not None or not (pkey[1] or pkey[2]):
                continue
            eid = self.by_print.get(pkey)
            if eid is not None and eid not in used:
                ids[i] = eid
                used.add(eid)
        return ids

    def _is_new_page(self, elements: list[dict[str, Any]], ids: list[int | None], url: str) -> bool:
        if not self.owners or not elements:
            return False
        docs = {str(e["_doc"]) for e in elements if e.get("_doc")}
        if docs and self.docs and not docs & self.docs:
            return True
        return url != self.assigned_url and all(eid is None for eid in ids)

    def assign(self, elements: list[dict[str, Any]], url: str = "") -> ElementMap:
        """Give each element (in display order) its stable ID. Returns the new element map."""
        ids = self._match(elements)
        self.was_reset = self._is_new_page(elements, ids, url)
        if self.was_reset:
            self.reset()
            ids = [None] * len(elements)
        self.docs.update(str(e["_doc"]) for e in elements if e.get("_doc"))
        self.assigned_url = url
        result: ElementMap = {}
        for elem, eid in zip(elements, ids, strict=True):
            if eid is None:
                eid = self.next_id
                self.next_id += 1
            result[eid] = elem
            self._remember(eid, elem)
        self._forget_oldest(keep=set(result))
        return result

    def _remember(self, eid: int, elem: dict[str, Any]) -> None:
        old = self.owners.get(eid)
        if old is not None:
            if old[0] is not None and self.by_key.get(old[0]) == eid:
                del self.by_key[old[0]]
            if self.by_print.get(old[1]) == eid:
                del self.by_print[old[1]]
        key = elem.get("_key")
        pkey = print_key(elem)
        if key:
            self.by_key[key] = eid
        self.by_print[pkey] = eid
        self.owners[eid] = (key, pkey)

    def _forget_oldest(self, keep: set[int]) -> None:
        excess = len(self.owners) - MAX_REMEMBERED
        if excess <= 0:
            return
        for eid in sorted(e for e in self.owners if e not in keep)[:excess]:
            key, pkey = self.owners.pop(eid)
            if key is not None and self.by_key.get(key) == eid:
                del self.by_key[key]
            if self.by_print.get(pkey) == eid:
                del self.by_print[pkey]
