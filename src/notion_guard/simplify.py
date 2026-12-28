"""Convert between Notion's verbose property objects and plain values.

Reading: every property becomes a string, number, bool, list or None, which is
what a model can reason about without wasting context.

Writing: a plain value is turned back into the payload Notion expects, using
the property type taken from the page or the database schema. Types that
cannot be written safely (formulas, rollups, people, relations, files) are
rejected instead of guessed.
"""

from __future__ import annotations

from typing import Any

WRITABLE_TYPES = {
    "title",
    "rich_text",
    "number",
    "select",
    "status",
    "multi_select",
    "date",
    "checkbox",
    "url",
    "email",
    "phone_number",
}


class UnsupportedProperty(ValueError):
    pass


def _plain_text(rich: list[dict[str, Any]] | None) -> str:
    return "".join(part.get("plain_text", "") for part in rich or [])


def read_property(prop: dict[str, Any]) -> Any:
    kind = prop.get("type")
    value = prop.get(kind)
    if kind in ("title", "rich_text"):
        return _plain_text(value)
    if kind in ("number", "checkbox", "url", "email", "phone_number"):
        return value
    if kind in ("select", "status"):
        return value.get("name") if value else None
    if kind == "multi_select":
        return [option.get("name") for option in value or []]
    if kind == "date":
        if not value:
            return None
        return value["start"] if not value.get("end") else f"{value['start']}/{value['end']}"
    if kind == "people":
        return [person.get("name") or person.get("id") for person in value or []]
    if kind == "relation":
        return [item.get("id") for item in value or []]
    if kind == "formula":
        inner = value or {}
        return inner.get(inner.get("type"))
    if kind in ("created_time", "last_edited_time"):
        return value
    if kind == "files":
        return [item.get("name") for item in value or []]
    return None


def read_properties(properties: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {name: read_property(prop) for name, prop in properties.items()}


def page_title(page: dict[str, Any]) -> str:
    for prop in page.get("properties", {}).values():
        if prop.get("type") == "title":
            return _plain_text(prop.get("title"))
    return ""


def simplify_page(page: dict[str, Any]) -> dict[str, Any]:
    parent = page.get("parent", {})
    return {
        "id": page.get("id"),
        "title": page_title(page),
        "database_id": parent.get("database_id"),
        "url": page.get("url"),
        "last_edited_time": page.get("last_edited_time"),
        "properties": read_properties(page.get("properties", {})),
    }


def _rich(text: str) -> list[dict[str, Any]]:
    return [{"type": "text", "text": {"content": text}}]


def write_property(kind: str, value: Any) -> dict[str, Any]:
    """Build the Notion payload for one property of type `kind`."""
    if kind not in WRITABLE_TYPES:
        raise UnsupportedProperty(f"properties of type '{kind}' cannot be written")
    if kind == "title":
        return {"title": _rich(str(value))}
    if kind == "rich_text":
        return {"rich_text": _rich("" if value is None else str(value))}
    if kind == "number":
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
            raise UnsupportedProperty("number properties need a numeric value")
        return {"number": value}
    if kind in ("select", "status"):
        return {kind: None if value is None else {"name": str(value)}}
    if kind == "multi_select":
        if not isinstance(value, list):
            raise UnsupportedProperty("multi_select properties need a list of names")
        return {"multi_select": [{"name": str(name)} for name in value]}
    if kind == "date":
        if value is None:
            return {"date": None}
        start, _, end = str(value).partition("/")
        return {"date": {"start": start, "end": end or None}}
    if kind == "checkbox":
        if not isinstance(value, bool):
            raise UnsupportedProperty("checkbox properties need true or false")
        return {"checkbox": value}
    return {kind: value}


def block_text(block: dict[str, Any]) -> str:
    kind = block.get("type", "")
    text = _plain_text(block.get(kind, {}).get("rich_text"))
    prefix = {
        "heading_1": "# ",
        "heading_2": "## ",
        "heading_3": "### ",
        "bulleted_list_item": "- ",
        "numbered_list_item": "1. ",
        "to_do": "[x] " if block.get(kind, {}).get("checked") else "[ ] ",
        "quote": "> ",
    }.get(kind, "")
    return prefix + text if text else ""
