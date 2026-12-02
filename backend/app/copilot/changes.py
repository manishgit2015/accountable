"""Proposed changes (section 5.7, R139–R142): what a change card shows, and the one request the browser sends on a
confirm (R143, ADR-030).

The record's name, each field's value now, and a delete's impact are read from the API, never taken from the model
(V-B21). Values are written as the screens write them. The `request` is one changing endpoint of sections 5.3 and
5.4 on an existing record, and anything else is refused before it's returned (SEC-21). Nothing here sends it.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from app.copilot.formats import label, shown
from app.copilot.tools import RESOURCES, Reads, ToolProblem
from app.rules import CLOSED_STAGES, STAGES, USUAL_PROBABILITY

EDITABLE = {
    "organization": ("name", "website", "industry", "notes"),
    "contact": ("name", "organization_id", "email", "phone", "job_title", "status"),
    "deal": ("name", "organization_id", "contact_id", "stage", "value", "close_date", "probability"),
}
ACTIVITY_CREATE = ("type", "description", "contact_id", "deal_id", "occurred_at", "follow_up_date", "done")
ACTIVITY_UPDATE = ("type", "description", "occurred_at", "follow_up_date", "done")
REQUIRED = {
    "organization": ("name",),
    "contact": ("name", "organization_id"),
    "deal": ("name", "organization_id", "contact_id", "stage", "value", "close_date"),
    "activity": ("type", "description"),
}
FIELD_LABELS = {
    "name": "Name",
    "website": "Website",
    "industry": "Industry",
    "notes": "Notes",
    "organization_id": "Organization",
    "contact_id": "Contact",
    "deal_id": "Deal",
    "email": "Email",
    "phone": "Phone",
    "job_title": "Job title",
    "status": "Status",
    "stage": "Stage",
    "value": "Value",
    "close_date": "Close date",
    "probability": "Probability",
    "type": "Type",
    "description": "Description",
    "occurred_at": "When",
    "follow_up_date": "Follow-up date",
    "done": "Follow-up",
}
# The record a link field names, and the field of a record that holds that link's name.
LINKS = {"organization_id": "organization", "contact_id": "contact", "deal_id": "deal"}
LINK_NAMES = {"organization_id": "organization_name", "contact_id": "contact_name"}

_RESOURCE = "(organizations|contacts|deals|activities)"
_ID = "[1-9][0-9]*"
ALLOWED_REQUESTS = (
    ("POST", re.compile(f"/api/{_RESOURCE}")),
    ("PATCH", re.compile(f"/api/{_RESOURCE}/{_ID}")),
    ("DELETE", re.compile(f"/api/{_RESOURCE}/{_ID}")),
    ("POST", re.compile(f"/api/deals/{_ID}/move")),
)


def is_allowed_request(method: str, path: str) -> bool:
    """One changing endpoint of sections 5.3 and 5.4 (SEC-21). The browser checks the same list again."""
    return any(method == m and pattern.fullmatch(path) for m, pattern in ALLOWED_REQUESTS)


def _field(name: str, before: str | None, after: str | None) -> dict[str, Any]:
    return {"label": FIELD_LABELS.get(name, name), "before": before, "after": after}


def _short(text: str, limit: int = 60) -> str:
    return text if len(text) <= limit else f"{text[: limit - 1].rstrip()}…"


def _record_name(kind: str, record: dict[str, Any]) -> str:
    if kind == "activity":
        return _short(str(record.get("description") or "activity"))
    return str(record.get("name"))


def _checked_fields(fields: Any, allowed: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(fields, dict) or not fields:
        raise ToolProblem("fields must name at least one field to set.")
    unknown = sorted(set(fields) - set(allowed))
    if unknown:
        raise ToolProblem(f"These fields can't be set: {', '.join(unknown)}. The fields are {', '.join(allowed)}.")
    return dict(fields)


def _kind(args: dict[str, Any]) -> str:
    kind = args.get("kind")
    if kind not in RESOURCES:
        raise ToolProblem("kind must be organization, contact, deal or activity.")
    return str(kind)


def _record_id(value: Any, what: str = "id") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ToolProblem(f"{what} must be a record's ID, a positive whole number.")
    return value


class Changes:
    """Builds proposed changes for one question, reading through the same Reads (and so the same call limit)."""

    def __init__(self, reads: Reads, now: datetime) -> None:
        self.reads = reads
        self.today: date = now.date()

    async def propose(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        if tool == "propose_move":
            change = await self._move(_record_id(args.get("deal_id"), "deal_id"), args.get("stage"))
        elif tool == "propose_delete":
            change = await self._delete(_kind(args), _record_id(args.get("id")))
        elif tool == "propose_update":
            change = await self._update(_kind(args), _record_id(args.get("id")), args.get("fields"))
        else:
            change = await self._create(_kind(args), args.get("fields"))
        request = change["request"]
        if not is_allowed_request(request["method"], request["path"]):
            raise ToolProblem("That change isn't one Accountable allows.")  # never returned (SEC-21)
        return change

    async def _current(self, kind: str, record_id: int) -> dict[str, Any]:
        """The record as the API has it now. Activities have no record endpoint, so they're found in their list."""
        if kind != "activity":
            record = await self.reads.fetch(f"/api/{RESOURCES[kind]}/{record_id}")
        else:
            found = [a for a in await self.reads.fetch("/api/activities") if a.get("id") == record_id]
            if not found:
                raise ToolProblem("No activity has that ID.")
            record = found[0]
        self.reads.remember(kind, record)
        return record

    async def _link_name(self, field: str, value: Any) -> str:
        """The name of the record a link field points to, which must exist."""
        kind = LINKS[field]
        record = await self._current(kind, _record_id(value, field))
        return str(record["name"])

    async def _shown(self, field: str, value: Any) -> str | None:
        if field in LINKS and value is not None:
            return await self._link_name(field, value)
        return shown(field, value)

    def _link(self, kind: str, record: dict[str, Any]) -> dict[str, Any]:
        return {"kind": kind, "id": record["id"], "name": _record_name(kind, record)}

    async def _move(self, deal_id: int, stage: Any) -> dict[str, Any]:
        if stage not in STAGES:
            raise ToolProblem(f"stage must be one of {', '.join(STAGES)}.")
        deal = await self._current("deal", deal_id)
        if deal["stage"] == stage:
            raise ToolProblem(f"{deal['name']} is already in {label(stage)}.")
        column = sorted(
            (d for d in await self.reads.fetch("/api/deals") if d["stage"] == stage and d["id"] != deal_id),
            key=lambda d: d["position"],
        )
        fields = [_field("stage", label(deal["stage"]), label(stage))]
        fields += self._stage_effects(deal, stage, probability_sent=False)
        return {
            "kind": "move",
            "summary": f"Move {deal['name']} from {label(deal['stage'])} to {label(stage)}.",
            "record": self._link("deal", deal),
            "fields": fields,
            "delete_impact": None,
            # To the top of the target column, as a stage change on the deal's form does (R67).
            "request": {
                "method": "POST",
                "path": f"/api/deals/{deal_id}/move",
                "body": {"stage": stage, "before_id": None, "after_id": column[0]["id"] if column else None},
            },
        }

    def _stage_effects(self, deal: dict[str, Any], stage: str, probability_sent: bool) -> list[dict[str, Any]]:
        """What else a stage change does, as the screens show it: R15's probability and R16's close date."""
        rows = []
        if not probability_sent and deal["probability"] != USUAL_PROBABILITY[stage]:
            rows.append(
                _field(
                    "probability",
                    shown("probability", deal["probability"]),
                    shown("probability", USUAL_PROBABILITY[stage]),
                )
            )
        today = self.today.isoformat()
        if stage in CLOSED_STAGES and deal["close_date"] != today:
            rows.append(_field("close_date", shown("close_date", deal["close_date"]), shown("close_date", today)))
        return rows

    async def _delete(self, kind: str, record_id: int) -> dict[str, Any]:
        record = await self._current(kind, record_id)
        impact = None
        if kind != "activity":
            impact = await self.reads.fetch(f"/api/{RESOURCES[kind]}/{record_id}/delete-impact")
        name = _record_name(kind, record)
        return {
            "kind": "delete",
            "summary": f"Delete {name}?",
            "record": self._link(kind, record),
            "fields": [],
            "delete_impact": impact,
            "request": {"method": "DELETE", "path": f"/api/{RESOURCES[kind]}/{record_id}", "body": None},
        }

    async def _update(self, kind: str, record_id: int, raw: Any) -> dict[str, Any]:
        fields = _checked_fields(raw, ACTIVITY_UPDATE if kind == "activity" else EDITABLE[kind])
        record = await self._current(kind, record_id)
        rows = []
        for name, after in fields.items():
            if record.get(name) == after:
                continue
            before = record.get(LINK_NAMES[name]) if name in LINK_NAMES else shown(name, record.get(name))
            rows.append(_field(name, before, await self._shown(name, after)))
        if kind == "deal" and fields.get("stage") not in (None, record["stage"]):
            rows += self._stage_effects(record, fields["stage"], probability_sent="probability" in fields)
        if not rows:
            raise ToolProblem("Nothing would change: the record already has those values.")
        name = _record_name(kind, record)
        return {
            "kind": "update",
            "summary": f"Change {name}.",
            "record": self._link(kind, record),
            "fields": rows,
            "delete_impact": None,
            "request": {"method": "PATCH", "path": f"/api/{RESOURCES[kind]}/{record_id}", "body": fields},
        }

    async def _create(self, kind: str, raw: Any) -> dict[str, Any]:
        fields = _checked_fields(raw, ACTIVITY_CREATE if kind == "activity" else EDITABLE[kind])
        missing = [f for f in REQUIRED[kind] if fields.get(f) in (None, "")]
        if kind == "activity" and (fields.get("contact_id") is None) == (fields.get("deal_id") is None):
            missing.append("contact_id or deal_id (one of them)")
        if missing:
            raise ToolProblem(f"Ask the person for: {', '.join(missing)}.")
        rows = [_field(name, None, await self._shown(name, value)) for name, value in fields.items()]
        if kind == "deal" and "probability" not in fields and fields.get("stage") in USUAL_PROBABILITY:
            rows.append(_field("probability", None, shown("probability", USUAL_PROBABILITY[fields["stage"]])))
        what = f"{label(str(fields['type'])).lower()} " if kind == "activity" else f"{kind} "
        title = _short(str(fields.get("name") or fields.get("description")))
        return {
            "kind": "create",
            "summary": f"Add the {what}{title}.",
            "record": None,
            "fields": rows,
            "delete_impact": None,
            "request": {"method": "POST", "path": f"/api/{RESOURCES[kind]}", "body": fields},
        }
