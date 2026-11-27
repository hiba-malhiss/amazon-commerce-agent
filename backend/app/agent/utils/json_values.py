"""Helpers for JSON values from outside (API responses)."""

from pydantic import JsonValue

# API text is untrusted and can be long: capped before any prompt sees it
MAX_TEXT_CHARS = 600
MAX_LIST_ITEMS = 8


def cap(value: JsonValue) -> JsonValue:
    """`value` with long text cut and long lists shortened, at every level: a string, a list, or
    a dict of them (e.g. a list of reviews, each with a long text)."""
    if isinstance(value, str) and len(value) > MAX_TEXT_CHARS:
        return value[:MAX_TEXT_CHARS].rstrip() + "…"
    if isinstance(value, list):
        return [cap(item) for item in value[:MAX_LIST_ITEMS]]
    if isinstance(value, dict):
        return {key: cap(item) for key, item in value.items()}
    return value
