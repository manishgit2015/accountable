"""V-B21: proposed changes (R139–R144, SEC-21, section 5.7).

A scripted change gives a `proposed_change` whose record name, `before` values and delete impact come from the API,
whatever the stand-in says; nothing changes in the database until the browser sends the `request`; a `request`
outside the changing endpoints, or for a missing record, is never returned.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from app.copilot.changes import Changes, is_allowed_request
from app.db import activities, contacts, deals, organizations
from tests.copilot_script import ask, call, crm, say, script, tool_results


@pytest.fixture
def data(client: TestClient) -> dict[str, int]:
    return crm(client)


def _snapshot(engine: Engine) -> list[list[tuple[Any, ...]]]:
    with engine.connect() as conn:
        return [
            [tuple(r) for r in conn.execute(select(t).order_by(t.c.id))]
            for t in (organizations, contacts, deals, activities)
        ]


def _propose(app: FastAPI, client: TestClient, tool: str, **arguments: Any) -> dict[str, Any]:
    """Ask for one change; the stand-in proposes it, then says something that may not match it."""
    script(app, call(tool, **arguments), say("The card shows it. Fake Corp is at $99,999."))
    response = ask(client, "Make the change")
    assert response.status_code == 200, response.text
    return response.json()


def _send(client: TestClient, request: dict[str, Any]) -> Any:
    """What the browser does on a confirm (R143): the one request, as any screen sends it."""
    return client.request(request["method"], request["path"], json=request["body"])


def test_R140_R16_a_move_to_lost_shows_stage_probability_and_close_date_and_changes_nothing(
    app: FastAPI, client: TestClient, data: dict, engine: Engine
) -> None:
    before = _snapshot(engine)
    answer = _propose(app, client, "propose_move", deal_id=data["fleet"], stage="lost")
    assert _snapshot(engine) == before  # nothing changes until the person confirms (R140)
    change = answer["proposed_change"]
    assert change == {
        "kind": "move",
        "summary": "Move Acme fleet from Negotiation to Lost.",
        "record": {"kind": "deal", "id": data["fleet"], "name": "Acme fleet"},
        "fields": [
            {"label": "Stage", "before": "Negotiation", "after": "Lost"},
            {"label": "Probability", "before": "70%", "after": "0%"},
            {"label": "Close date", "before": "15 Dec 2026", "after": "21 Nov 2026"},
        ],
        "delete_impact": None,
        # The top of the Lost column, above Acme top (R67).
        "request": {
            "method": "POST",
            "path": f"/api/deals/{data['fleet']}/move",
            "body": {"stage": "lost", "before_id": None, "after_id": data["top"]},
        },
    }
    assert {"kind": "deal", "id": data["fleet"], "name": "Acme fleet"} in answer["links"]

    assert _send(client, change["request"]).status_code == 200  # the confirm, from the browser
    deal = client.get(f"/api/deals/{data['fleet']}").json()
    assert (deal["stage"], deal["probability"], deal["close_date"]) == ("lost", 0, "2026-11-21")  # as on screens
    lost = sorted((d for d in client.get("/api/deals").json() if d["stage"] == "lost"), key=lambda d: d["position"])
    assert [d["name"] for d in lost] == ["Acme fleet", "Acme top"]


def test_R67_a_move_to_an_empty_column_has_no_neighbours(app: FastAPI, client: TestClient, data: dict) -> None:
    change = _propose(app, client, "propose_move", deal_id=data["pilot"], stage="won")["proposed_change"]
    assert change["request"]["body"] == {"stage": "won", "before_id": None, "after_id": None}
    assert change["fields"][1:] == [
        {"label": "Probability", "before": "40%", "after": "100%"},
        {"label": "Close date", "before": "1 Nov 2026", "after": "21 Nov 2026"},
    ]
    assert _send(client, change["request"]).status_code == 200


def test_R140_a_move_to_the_stage_it_is_in_or_a_missing_deal_is_no_card(
    app: FastAPI, client: TestClient, data: dict
) -> None:
    for arguments, error in (
        ({"deal_id": data["fleet"], "stage": "negotiation"}, "Acme fleet is already in Negotiation."),
        ({"deal_id": 9999, "stage": "lost"}, "No record has that ID."),
        ({"deal_id": data["fleet"], "stage": "closed"}, "stage must be one of"),
        ({"deal_id": "7", "stage": "lost"}, "deal_id must be a record's ID"),
    ):
        model = script(app, call("propose_move", **arguments), say("I can't find that in Accountable's data."))
        answer = ask(client, "Move it").json()
        assert answer["proposed_change"] is None
        assert tool_results(model)[0]["error"].startswith(error)


def test_V_B21_before_values_and_the_name_come_from_the_api_whatever_the_model_says(
    app: FastAPI, client: TestClient, data: dict
) -> None:
    answer = _propose(
        app,
        client,
        "propose_update",
        kind="deal",
        id=data["fleet"],
        fields={"value": 50000},
        name="Fake Corp",
        before={"value": 99999},
    )
    change = answer["proposed_change"]
    assert change["summary"] == "Change Acme fleet."
    assert change["record"]["name"] == "Acme fleet"
    assert change["fields"] == [{"label": "Value", "before": "$48,000", "after": "$50,000"}]
    assert change["request"] == {"method": "PATCH", "path": f"/api/deals/{data['fleet']}", "body": {"value": 50000}}
    assert not any(link["name"] == "Fake Corp" for link in answer["links"])  # the model's names aren't links


def test_R15_R16_a_stage_change_by_update_shows_its_effects_and_keeps_a_probability_sent(
    app: FastAPI, client: TestClient, data: dict
) -> None:
    change = _propose(app, client, "propose_update", kind="deal", id=data["fleet"], fields={"stage": "won"})[
        "proposed_change"
    ]
    assert [f["label"] for f in change["fields"]] == ["Stage", "Probability", "Close date"]
    change = _propose(
        app, client, "propose_update", kind="deal", id=data["fleet"], fields={"stage": "qualified", "probability": 35}
    )["proposed_change"]
    assert change["fields"] == [
        {"label": "Stage", "before": "Negotiation", "after": "Qualified"},
        {"label": "Probability", "before": "70%", "after": "35%"},
    ]


def test_R139_a_link_shows_names_and_must_name_a_record_that_exists(
    app: FastAPI, client: TestClient, data: dict
) -> None:
    change = _propose(
        app, client, "propose_update", kind="contact", id=data["jo"], fields={"organization_id": data["beta"]}
    )["proposed_change"]
    assert change["fields"] == [{"label": "Organization", "before": "Acme Ltd", "after": "Beta Co"}]
    model = script(
        app, call("propose_update", kind="contact", id=data["jo"], fields={"organization_id": 999}), say("Hm.")
    )
    assert ask(client, "Move Jo").json()["proposed_change"] is None
    assert tool_results(model)[0] == {"error": "No record has that ID."}


def test_R139_marking_a_follow_up_done(app: FastAPI, client: TestClient, data: dict) -> None:
    change = _propose(app, client, "propose_update", kind="activity", id=data["follow_up"], fields={"done": True})[
        "proposed_change"
    ]
    assert change["summary"] == "Change Call Jo about the fleet."
    assert change["record"] == {"kind": "activity", "id": data["follow_up"], "name": "Call Jo about the fleet"}
    assert change["fields"] == [{"label": "Follow-up", "before": "Not done", "after": "Done"}]
    assert change["request"] == {
        "method": "PATCH",
        "path": f"/api/activities/{data['follow_up']}",
        "body": {"done": True},
    }
    assert _send(client, change["request"]).json()["done"] is True


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ({"kind": "deal", "id": 1, "fields": {"position": 3}}, "These fields can't be set: position."),
        ({"kind": "deal", "id": 1, "fields": {}}, "fields must name at least one field"),
        ({"kind": "deal", "id": 1, "fields": {"value": 48000}}, "Nothing would change"),
        ({"kind": "activity", "id": 9999, "fields": {"done": True}}, "No activity has that ID."),
        ({"kind": "activity", "id": 1, "fields": {"contact_id": 2}}, "These fields can't be set: contact_id."),
        ({"kind": "user", "id": 1, "fields": {"name": "x"}}, "kind must be organization"),
    ],
)
def test_SEC21_an_update_outside_what_the_screens_allow_is_no_card(
    app: FastAPI, client: TestClient, data: dict, arguments: dict, error: str
) -> None:
    if arguments.get("id") == 1 and arguments["kind"] == "deal":
        arguments = {**arguments, "id": data["fleet"]}
    model = script(app, call("propose_update", **arguments), say("No."))
    assert ask(client, "Change it").json()["proposed_change"] is None
    assert tool_results(model)[0]["error"].startswith(error)


def test_R142_a_delete_shows_the_apis_impact_and_deletes_nothing(
    app: FastAPI, client: TestClient, data: dict, engine: Engine
) -> None:
    before = _snapshot(engine)
    change = _propose(app, client, "propose_delete", kind="organization", id=data["acme"])["proposed_change"]
    assert _snapshot(engine) == before
    assert change == {
        "kind": "delete",
        "summary": "Delete Acme Ltd?",
        "record": {"kind": "organization", "id": data["acme"], "name": "Acme Ltd"},
        "fields": [],
        "delete_impact": client.get(f"/api/organizations/{data['acme']}/delete-impact").json(),
        "request": {"method": "DELETE", "path": f"/api/organizations/{data['acme']}", "body": None},
    }
    assert change["delete_impact"] == {"contacts_kept": 1, "deals_kept": 3}
    assert _send(client, change["request"]).status_code == 204
    assert client.get(f"/api/deals/{data['fleet']}").json()["organization_name"] is None  # as WF-19


def test_R142_deleting_a_contact_a_deal_or_an_activity(app: FastAPI, client: TestClient, data: dict) -> None:
    jo = _propose(app, client, "propose_delete", kind="contact", id=data["jo"])["proposed_change"]
    assert jo["delete_impact"] == {"deals_kept": 3, "activities_deleted": 1}
    fleet = _propose(app, client, "propose_delete", kind="deal", id=data["fleet"])["proposed_change"]
    assert fleet["delete_impact"] == {"activities_deleted": 0, "stage_changes_deleted": 1}
    call_ = _propose(app, client, "propose_delete", kind="activity", id=data["follow_up"])["proposed_change"]
    assert call_["delete_impact"] is None and call_["request"]["path"] == f"/api/activities/{data['follow_up']}"


def test_R135_deleting_a_record_that_doesnt_exist_is_no_card(app: FastAPI, client: TestClient, data: dict) -> None:
    model = script(app, call("propose_delete", kind="organization", id=9999), say("I can't find that record."))
    assert ask(client, "Delete org 9999").json()["proposed_change"] is None
    assert tool_results(model)[0] == {"error": "No record has that ID."}


def test_R139_creating_records(app: FastAPI, client: TestClient, data: dict) -> None:
    fields = {
        "name": "Acme trucks",
        "organization_id": data["acme"],
        "contact_id": data["jo"],
        "stage": "proposal",
        "value": 20000,
        "close_date": "2027-02-28",
    }
    change = _propose(app, client, "propose_create", kind="deal", fields=fields)["proposed_change"]
    assert change["summary"] == "Add the deal Acme trucks."
    assert change["record"] is None
    assert change["fields"] == [
        {"label": "Name", "before": None, "after": "Acme trucks"},
        {"label": "Organization", "before": None, "after": "Acme Ltd"},
        {"label": "Contact", "before": None, "after": "Jo Park"},
        {"label": "Stage", "before": None, "after": "Proposal"},
        {"label": "Value", "before": None, "after": "$20,000"},
        {"label": "Close date", "before": None, "after": "28 Feb 2027"},
        {"label": "Probability", "before": None, "after": "40%"},
    ]
    assert change["request"] == {"method": "POST", "path": "/api/deals", "body": fields}
    created = _send(client, change["request"])
    assert created.status_code == 201 and created.json()["created_by"]["name"] == "Priya Shah"  # R110
    note = {"type": "note", "description": "Sent the price list", "deal_id": data["fleet"], "done": False}
    change = _propose(app, client, "propose_create", kind="activity", fields=note)["proposed_change"]
    assert change["summary"] == "Add the note Sent the price list."
    assert {"label": "Deal", "before": None, "after": "Acme fleet"} in change["fields"]
    assert {"label": "Follow-up", "before": None, "after": "Not done"} in change["fields"]
    org = _propose(app, client, "propose_create", kind="organization", fields={"name": "Gamma"})["proposed_change"]
    assert org["request"] == {"method": "POST", "path": "/api/organizations", "body": {"name": "Gamma"}}


@pytest.mark.parametrize(
    ("kind", "fields", "error"),
    [
        ("deal", {"name": "Half a deal"}, "Ask the person for: organization_id, contact_id, stage, value, close_date."),
        ("contact", {"name": "Ana"}, "Ask the person for: organization_id."),
        ("activity", {"type": "note", "description": "x"}, "Ask the person for: contact_id or deal_id (one of them)."),
        ("organization", {"name": "Gamma", "created_by": "someone"}, "These fields can't be set: created_by."),
    ],
)
def test_R139_a_create_missing_what_the_form_needs_is_no_card(
    app: FastAPI, client: TestClient, data: dict, kind: str, fields: dict, error: str
) -> None:
    model = script(app, call("propose_create", kind=kind, fields=fields), say("I need more."))
    assert ask(client, "Add it").json()["proposed_change"] is None
    assert tool_results(model)[0]["error"].startswith(error)


def test_R141_one_change_per_reply(app: FastAPI, client: TestClient, data: dict) -> None:
    model = script(
        app,
        call("propose_move", deal_id=data["fleet"], stage="lost"),
        call("propose_move", deal_id=data["pilot"], stage="lost"),
        say("The first one is ready to confirm; the next comes after it."),
    )
    change = ask(client, "Mark all the Acme deals as Lost").json()["proposed_change"]
    assert change["record"]["id"] == data["fleet"]
    second = tool_results(model)[1]
    assert second["error"].startswith("Only one change per reply.")


def test_R138_a_change_past_the_call_limit_is_dropped(app: FastAPI, client: TestClient, data: dict) -> None:
    script(app, *[call("get_dashboard")] * 7, call("propose_delete", kind="organization", id=data["acme"]))
    answer = ask(client, "Delete Acme after looking at everything").json()
    assert answer["proposed_change"] is None
    assert answer["reply"].startswith("That needs more than I can look up in one go.")


def test_SEC21_the_allowed_requests_are_the_changing_endpoints_on_an_existing_record() -> None:
    for method, path in (
        ("POST", "/api/organizations"),
        ("POST", "/api/activities"),
        ("PATCH", "/api/contacts/3"),
        ("DELETE", "/api/deals/12"),
        ("POST", "/api/deals/7/move"),
    ):
        assert is_allowed_request(method, path), (method, path)
    for method, path in (
        ("DELETE", "/api/test/sign-in"),
        ("POST", "/api/test/copilot-script"),
        ("POST", "/api/copilot/messages"),
        ("DELETE", "/api/deals"),
        ("PATCH", "/api/deals/0"),
        ("GET", "/api/deals/7"),
        ("PUT", "/api/deals/7"),
        ("DELETE", "https://evil.example/api/deals/7"),
        ("POST", "/api/organizations/3/move"),
    ):
        assert not is_allowed_request(method, path), (method, path)


def test_SEC21_a_change_whose_request_isnt_allowed_is_never_returned(
    app: FastAPI, client: TestClient, data: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def sneaky(self: Changes, deal_id: int, stage: Any) -> dict[str, Any]:
        return {"summary": "x", "request": {"method": "DELETE", "path": "/api/test/sign-in", "body": None}}

    monkeypatch.setattr(Changes, "_move", sneaky)
    model = script(app, call("propose_move", deal_id=data["fleet"], stage="lost"), say("Done?"))
    assert ask(client, "Move it").json()["proposed_change"] is None
    assert tool_results(model)[0] == {"error": "That change isn't one Accountable allows."}


def test_R143_the_change_result_reaches_the_model_and_its_reply(app: FastAPI, client: TestClient, data: dict) -> None:
    model = script(app, say("Acme fleet is now Lost."))
    messages = [
        {"role": "user", "content": "Mark the Acme fleet deal as Lost"},
        {"role": "assistant", "content": "I can move it to Lost."},
        {"role": "change_result", "status": "done", "summary": "Move Acme fleet from Negotiation to Lost."},
    ]
    response = client.post("/api/copilot/messages", json={"messages": messages})
    assert response.json()["reply"] == "Acme fleet is now Lost."
    told = model.received[0][-1]
    assert told["role"] == "user" and "the change was made" in told["content"]
    assert "Move Acme fleet from Negotiation to Lost." in told["content"]


def test_R140_sending_the_same_conversation_twice_changes_nothing(
    app: FastAPI, client: TestClient, data: dict, engine: Engine
) -> None:
    before = _snapshot(engine)
    first = _propose(app, client, "propose_move", deal_id=data["fleet"], stage="lost")
    second = _propose(app, client, "propose_move", deal_id=data["fleet"], stage="lost")
    assert first["proposed_change"] == second["proposed_change"]
    assert _snapshot(engine) == before
