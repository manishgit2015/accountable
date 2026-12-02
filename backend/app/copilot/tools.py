"""The tools the model can call (R137–R139): reads, each one or two `GET`s through ApiReader, and change proposals.

A read narrows what the API returned to the records and fields the question needs, up to LIST_LIMIT records with
the full count, and never fills a gap (R138). A change tool only builds a proposed change for the person to
confirm (changes.py): nothing here sends one (R143).
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.copilot.api import ApiReader

LIST_LIMIT = 50
RESOURCES = {"organization": "organizations", "contact": "contacts", "deal": "deals", "activity": "activities"}
STAGES = ["new", "qualified", "proposal", "negotiation", "won", "lost"]
OPEN_STAGES = STAGES[:4]

# The fields each list keeps for the model: what a question needs, not the who-and-when of every row.
LIST_FIELDS = {
    "organization": ("id", "name", "industry", "website", "contact_count", "open_deal_count", "open_value"),
    "contact": ("id", "name", "organization_id", "organization_name", "email", "phone", "job_title", "status"),
    "deal": (
        "id",
        "name",
        "organization_id",
        "organization_name",
        "contact_id",
        "contact_name",
        "stage",
        "value",
        "probability",
        "expected_revenue",
        "close_date",
        "is_late",
    ),
    "activity": ("id", "type", "contact_id", "deal_id", "description", "occurred_at", "follow_up_date", "done"),
}

_KIND = {"type": "string", "enum": ["organization", "contact", "deal"]}
_ANY_KIND = {"type": "string", "enum": ["organization", "contact", "deal", "activity"]}
_ID = {"type": "integer", "minimum": 1}
_NAME = {"type": "string", "description": "Part of the name, any case"}


def _tool(name: str, description: str, properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": list(required)},
        },
    }


READ_TOOLS = [
    _tool("list_organizations", "List organizations, optionally by name.", {"name": _NAME}),
    _tool(
        "list_contacts",
        "List contacts, optionally by name, status or organization.",
        {
            "name": _NAME,
            "status": {"type": "string", "enum": ["lead", "qualified", "customer"]},
            "organization_id": _ID,
        },
    ),
    _tool(
        "list_deals",
        "List deals, optionally by name, stage, organization or contact, only open ones, or only late ones.",
        {
            "name": _NAME,
            "stage": {"type": "string", "enum": STAGES},
            "open": {"type": "boolean"},
            "late": {"type": "boolean"},
            "organization_id": _ID,
            "contact_id": _ID,
        },
    ),
    _tool(
        "list_activities",
        "List activities (notes, calls, emails) of a contact or a deal, or only open follow-ups.",
        {"contact_id": _ID, "deal_id": _ID, "open_follow_ups": {"type": "boolean"}},
    ),
    _tool("list_follow_ups", "The open follow-ups: overdue, due today and in the next 7 days.", {}),
    _tool("get_record", "One organization, contact or deal by ID.", {"kind": _KIND, "id": _ID}, ("kind", "id")),
    _tool(
        "get_timeline",
        "The activities and stage changes of an organization, contact or deal, newest first.",
        {"kind": _KIND, "id": _ID},
        ("kind", "id"),
    ),
    _tool(
        "search",
        "Find organizations, contacts and deals by name (at least 2 characters).",
        {"q": {"type": "string"}},
        ("q",),
    ),
    _tool(
        "get_dashboard",
        "Sales figures: open pipeline value, expected revenue, won this month, win rate, the last 12 months, "
        "open deals by stage, and counts of overdue follow-ups and late deals.",
        {},
    ),
]

_FIELDS = {"type": "object", "description": "The fields to set, with the API's names and values"}
CHANGE_TOOLS = [
    _tool(
        "propose_create",
        "Propose adding a record, for the person to confirm.",
        {"kind": _ANY_KIND, "fields": _FIELDS},
        ("kind", "fields"),
    ),
    _tool(
        "propose_update",
        "Propose changing fields of a record, for the person to confirm. Marks a follow-up done with done: true.",
        {"kind": _ANY_KIND, "id": _ID, "fields": _FIELDS},
        ("kind", "id", "fields"),
    ),
    _tool(
        "propose_move",
        "Propose moving a deal to another stage, Won and Lost included, for the person to confirm.",
        {"deal_id": _ID, "stage": {"type": "string", "enum": STAGES}},
        ("deal_id", "stage"),
    ),
    _tool(
        "propose_delete",
        "Propose deleting a record, for the person to confirm.",
        {"kind": _ANY_KIND, "id": _ID},
        ("kind", "id"),
    ),
]
TOOLS = READ_TOOLS + CHANGE_TOOLS
CHANGE_TOOL_NAMES = frozenset(t["function"]["name"] for t in CHANGE_TOOLS)


class ToolProblem(Exception):
    """The model asked for something the tool can't do. The message goes back to the model as the result."""


def narrowed(kind: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    """Up to LIST_LIMIT records with only LIST_FIELDS, and the full count (R138)."""
    fields = LIST_FIELDS[kind]
    result: dict[str, Any] = {"total": len(items), "items": [{k: i.get(k) for k in fields} for i in items[:LIST_LIMIT]]}
    if len(items) > LIST_LIMIT:
        result["note"] = f"Only the first {LIST_LIMIT} of {len(items)} are here. Ask for a narrower question."
    return result


def _matches_name(item: dict[str, Any], name: Any) -> bool:
    return not isinstance(name, str) or name.strip().lower() in str(item.get("name") or "").lower()


def _equal(item: dict[str, Any], args: dict[str, Any], *keys: str) -> bool:
    return all(args.get(k) is None or item.get(k) == args.get(k) for k in keys)


def _deal_wanted(deal: dict[str, Any], args: dict[str, Any]) -> bool:
    if args.get("open") is True and deal.get("stage") not in OPEN_STAGES:
        return False
    if args.get("late") is True and not deal.get("is_late"):
        return False
    return _matches_name(deal, args.get("name")) and _equal(deal, args, "stage", "organization_id", "contact_id")


def _activity_wanted(activity: dict[str, Any], args: dict[str, Any]) -> bool:
    if args.get("open_follow_ups") is True and (not activity.get("follow_up_date") or activity.get("done")):
        return False
    return _equal(activity, args, "contact_id", "deal_id")


WANTED: dict[str, Callable[[dict[str, Any], dict[str, Any]], bool]] = {
    "organization": lambda item, args: _matches_name(item, args.get("name")),
    "contact": lambda item, args: (
        _matches_name(item, args.get("name")) and _equal(item, args, "status", "organization_id")
    ),
    "deal": _deal_wanted,
    "activity": _activity_wanted,
}


def _kind_and_id(args: dict[str, Any], kinds: tuple[str, ...] = ("organization", "contact", "deal")) -> tuple[str, int]:
    kind, record_id = args.get("kind"), args.get("id")
    if kind not in kinds:
        raise ToolProblem(f"kind must be one of {', '.join(kinds)}.")
    if isinstance(record_id, bool) or not isinstance(record_id, int) or record_id < 1:
        raise ToolProblem("id must be a record's ID, a positive whole number.")
    return kind, record_id


class Reads:
    """The read tools for one question. `seen` keeps every record a result named, for the reply's links (R136)."""

    def __init__(self, reader: ApiReader) -> None:
        self.reader = reader
        self.seen: dict[tuple[str, int], str] = {}
        self._handlers: dict[str, Callable[[dict[str, Any]], Coroutine[Any, Any, Any]]] = {
            "list_organizations": lambda a: self._list("organization", a),
            "list_contacts": lambda a: self._list("contact", a),
            "list_deals": lambda a: self._list("deal", a),
            "list_activities": lambda a: self._list("activity", a),
            "list_follow_ups": self._follow_ups,
            "get_record": self._record,
            "get_timeline": self._timeline,
            "search": self._search,
            "get_dashboard": self._dashboard,
        }

    def handles(self, name: str) -> bool:
        return name in self._handlers

    async def run(self, name: str, args: dict[str, Any]) -> Any:
        return await self._handlers[name](args)

    def remember(self, kind: str, item: Any) -> None:
        """Note the records an API result names: the record itself, and the organization and contact it links."""
        if not isinstance(item, dict):
            return
        if isinstance(item.get("id"), int) and isinstance(item.get("name"), str):
            self.seen[(kind, item["id"])] = item["name"]
        for link in ("organization", "contact"):
            if isinstance(item.get(f"{link}_id"), int) and isinstance(item.get(f"{link}_name"), str):
                self.seen[(link, item[f"{link}_id"])] = item[f"{link}_name"]
        source = item.get("source")
        if isinstance(source, dict) and source.get("kind") in RESOURCES:
            self.remember(source["kind"], source)

    async def fetch(self, path: str, params: dict[str, str] | None = None) -> Any:
        status, body = await self.reader.get(path, params)
        if status == 404:
            raise ToolProblem("No record has that ID.")
        if status != 200:
            message = body.get("error", {}).get("message") if isinstance(body, dict) else None
            raise ToolProblem(message or "Accountable couldn't answer that.")
        return body

    async def _list(self, kind: str, args: dict[str, Any]) -> Any:
        items = [i for i in await self.fetch(f"/api/{RESOURCES[kind]}") if WANTED[kind](i, args)]
        for item in items[:LIST_LIMIT]:
            self.remember(kind, item)
        return narrowed(kind, items)

    async def _follow_ups(self, _: dict[str, Any]) -> Any:
        follow_ups = (await self.fetch("/api/dashboard"))["follow_ups"]
        fields = (*LIST_FIELDS["activity"], "source")
        result: dict[str, Any] = {"later_count": follow_ups["later_count"]}
        for when in ("overdue", "today", "next_7_days"):
            for item in follow_ups[when]:
                self.remember("activity", item)
            result[when] = [{k: i.get(k) for k in fields} for i in follow_ups[when]]
        return result

    async def _record(self, args: dict[str, Any]) -> Any:
        kind, record_id = _kind_and_id(args)
        record = await self.fetch(f"/api/{RESOURCES[kind]}/{record_id}")
        self.remember(kind, record)
        return {k: v for k, v in record.items() if k not in ("position", "created_by", "updated_by")}

    async def _timeline(self, args: dict[str, Any]) -> Any:
        kind, record_id = _kind_and_id(args)
        entries = await self.fetch(f"/api/{RESOURCES[kind]}/{record_id}/timeline")
        for entry in entries:
            self.remember("activity", entry)
        return {"total": len(entries), "items": entries[:LIST_LIMIT]}

    async def _search(self, args: dict[str, Any]) -> Any:
        q = args.get("q")
        if not isinstance(q, str) or not 2 <= len(q.strip()) <= 200:
            raise ToolProblem("q must be 2 to 200 characters.")
        results = await self.fetch("/api/search", {"q": q.strip()})
        for group, kind in (("organizations", "organization"), ("contacts", "contact"), ("deals", "deal")):
            for item in results[group]["items"]:
                self.remember(kind, item)
        return results

    async def _dashboard(self, _: dict[str, Any]) -> Any:
        board = await self.fetch("/api/dashboard")
        keep = ("today", "summary", "months", "open_by_stage", "counts")
        return {k: board[k] for k in keep}
