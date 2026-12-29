"""Shorter parameter schemas in the tool list, which clients send to the model on every step."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastmcp.server.transforms import Transform

if TYPE_CHECKING:
    from collections.abc import Sequence

    from fastmcp.tools import Tool

NULL = {"type": "null"}


def compact(schema: dict[str, Any]) -> dict[str, Any]:
    """Write ``X | None = None`` parameters as plain optional ``X``.

    Leaving a parameter out already means None, so spelling out the null branch and default of
    each one tells the model nothing. Only the listing changes: a call may still pass null.
    """
    properties = {}
    for name, prop in schema.get("properties", {}).items():
        branches = [b for b in prop.get("anyOf", []) if b != NULL]
        if len(branches) == 1 and NULL in prop["anyOf"] and prop.get("default", "") is None:
            rest = {k: v for k, v in prop.items() if k not in ("anyOf", "default")}
            prop = {**branches[0], **rest}
        properties[name] = prop
    return {**schema, "properties": properties} if properties else schema


class CompactSchemas(Transform):
    """List every tool with its ``compact`` schema."""

    async def list_tools(self, tools: Sequence[Tool]) -> Sequence[Tool]:
        return [t.model_copy(update={"parameters": compact(t.parameters)}) for t in tools]
