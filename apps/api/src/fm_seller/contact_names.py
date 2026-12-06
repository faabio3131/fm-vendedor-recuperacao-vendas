"""Normalize missing names without inventing a contact identity."""

from __future__ import annotations

_MISSING_NAMES = frozenset({"", "none", "null", "undefined", "sem nome"})


def clean_name(value: object) -> str:
    if not isinstance(value, str):
        return ""
    name = value.strip()
    return "" if name.casefold() in _MISSING_NAMES else name


def first_name(value: object) -> str:
    return next(iter(clean_name(value).split()), "")
