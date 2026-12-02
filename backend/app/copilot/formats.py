"""Values written as the screens write them (section 3.9 Writing, R136), for change cards: "$12,500", "40%",
"12 Nov 2026", "Negotiation". The same rules as frontend/src/lib/format.ts."""

from __future__ import annotations

from datetime import date
from typing import Any

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
LABELS = {
    "new": "New",
    "qualified": "Qualified",
    "proposal": "Proposal",
    "negotiation": "Negotiation",
    "won": "Won",
    "lost": "Lost",
    "lead": "Lead",
    "customer": "Customer",
    "note": "Note",
    "call": "Call",
    "email": "Email",
}


def money(value: int) -> str:
    return f"{'-' if value < 0 else ''}${abs(value):,}"


def percent(value: int) -> str:
    return f"{value}%"


def day(value: str) -> str:
    """ "2026-12-15" as "15 Dec 2026". A value that isn't a date is shown as it is."""
    try:
        d = date.fromisoformat(value[:10])
    except ValueError:
        return value
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def label(value: str) -> str:
    return LABELS.get(value, value)


def shown(field: str, value: Any) -> str | None:
    """One field's value as a screen shows it, or None for an empty one."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return "Done" if value else "Not done"
    if field == "value" and isinstance(value, int):
        return money(value)
    if field == "probability" and isinstance(value, int):
        return percent(value)
    if field in ("close_date", "follow_up_date", "occurred_at") and isinstance(value, str):
        return day(value) + (f", {value[11:16]}" if field == "occurred_at" and len(value) >= 16 else "")
    if field in ("stage", "status", "type") and isinstance(value, str):
        return label(value)
    return str(value)
