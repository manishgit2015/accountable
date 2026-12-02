"""V-B20: the copilot answers from the API's data, read as the signed-in person (R134, R137, R138, SEC-20, SEC-21).

The stand-in model is scripted to call each read tool. The tests check the tool results it was given are the API's
own figures, that every inner call carried the person's token, the limit of 8 calls, the narrowing of long lists,
and that a changing call or another path is refused before it's made.
"""

from __future__ import annotations

import time
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select

from app.auth import Unauthorized
from app.copilot.api import ApiReader, ApiRefused, TooManyCalls, is_read_path
from app.copilot.instructions import DONT_KNOW, TOO_MUCH
from app.db import activities, contacts, deals, organizations
from tests.copilot_script import ask, call, crm, say, script, tool_results


@pytest.fixture
def data(client: TestClient) -> dict[str, int]:
    return crm(client)


@pytest.fixture
def tokens(app: FastAPI) -> list[str]:
    """Every token the API checked while the test ran: the outer question's and each inner call's."""
    checker = app.state.token_checker
    seen: list[str] = []
    real = checker.person

    def spy(token: str) -> Any:
        seen.append(token)
        return real(token)

    checker.person = spy
    return seen


def _counts(engine: Engine) -> tuple[int, ...]:
    with engine.connect() as conn:
        return tuple(
            conn.execute(select(func.count()).select_from(t)).scalar_one()
            for t in (organizations, contacts, deals, activities)
        )


def test_R134_R137_the_dashboard_tool_passes_the_apis_own_figures(app: FastAPI, client: TestClient, data: dict) -> None:
    model = script(app, call("get_dashboard"), say("Expected revenue is {{summary.expected_revenue|money}}."))
    response = ask(client, "What's expected from the open pipeline?")
    assert response.status_code == 200, response.text
    board = client.get("/api/dashboard").json()
    (result,) = tool_results(model)
    assert result["summary"] == board["summary"]
    assert result["open_by_stage"] == board["open_by_stage"]
    assert result["counts"] == board["counts"] == {"overdue_follow_ups": 1, "late_deals": 1}
    expected = board["summary"]["expected_revenue"]
    assert expected == 48000 * 70 // 100 + 12500 * 40 // 100 + 9000 * 5 // 100
    assert response.json()["reply"] == f"Expected revenue is ${expected:,}."


def test_SEC20_every_inner_call_carries_the_persons_own_token(
    app: FastAPI, client: TestClient, data: dict, tokens: list[str]
) -> None:
    script(app, call("list_deals"), call("get_record", kind="deal", id=data["fleet"]), say("Done reading."))
    tokens.clear()
    assert ask(client, "Tell me about the fleet deal").status_code == 200
    token = client.headers["authorization"].removeprefix("Bearer ")
    assert tokens == [token, token, token]  # the question, then the two reads


def test_R137_the_list_tools_filter_and_keep_the_apis_values(app: FastAPI, client: TestClient, data: dict) -> None:
    model = script(
        app,
        call("list_deals", late=True),
        call("list_deals", open=True, organization_id=data["acme"]),
        call("list_deals", stage="lost"),
        call("list_deals", name="ROLLOUT"),
        call("list_contacts", organization_id=data["beta"]),
        call("list_contacts", status="customer"),
        call("list_organizations", name="acme"),
        say("Read."),
    )
    assert ask(client, "Which deals are late?").status_code == 200
    late, acme_open, lost, rollout, beta_people, customers, orgs = tool_results(model)
    api_deal = client.get(f"/api/deals/{data['pilot']}").json()
    assert late["total"] == 1 and late["items"][0] == {k: api_deal[k] for k in late["items"][0]}
    assert late["items"][0]["is_late"] is True and late["items"][0]["value"] == 12500
    assert sorted(d["name"] for d in acme_open["items"]) == ["Acme fleet", "Acme pilot"]
    assert [d["name"] for d in lost["items"]] == ["Acme top"]
    assert [d["name"] for d in rollout["items"]] == ["Beta rollout"]
    assert [c["name"] for c in beta_people["items"]] == ["Kim Ode"] and customers["total"] == 0
    assert orgs["items"] == [
        {
            "id": data["acme"],
            "name": "Acme Ltd",
            "industry": "Logistics",
            "website": None,
            "contact_count": 1,
            "open_deal_count": 2,
            "open_value": 60500,
        }
    ]
    assert "created_by" not in orgs["items"][0]  # narrowed to what a question needs (R138)


def test_R137_follow_ups_activities_records_timelines_and_search(app: FastAPI, client: TestClient, data: dict) -> None:
    model = script(
        app,
        call("list_follow_ups"),
        call("list_activities", open_follow_ups=True),
        call("list_activities", deal_id=data["fleet"]),
        call("get_record", kind="contact", id=data["jo"]),
        call("get_timeline", kind="deal", id=data["fleet"]),
        call("search", q="acme"),
        say("Read."),
    )
    assert ask(client, "Which follow-ups are overdue?").status_code == 200
    follow_ups, open_ones, fleet_activities, jo, timeline, found = tool_results(model)
    assert [f["description"] for f in follow_ups["overdue"]] == ["Call Jo about the fleet"]
    assert follow_ups["overdue"][0]["source"]["name"] == "Jo Park"
    assert follow_ups["today"] == [] and follow_ups["later_count"] == 0
    assert [a["id"] for a in open_ones["items"]] == [data["follow_up"]]
    assert fleet_activities["total"] == 0
    assert jo["name"] == "Jo Park" and jo["organization_name"] == "Acme Ltd" and "created_by" not in jo
    assert timeline["items"] == client.get(f"/api/deals/{data['fleet']}/timeline").json()
    assert found == client.get("/api/search", params={"q": "acme"}).json()


def test_R135_a_missing_record_or_a_bad_argument_is_told_to_the_model_not_invented(
    app: FastAPI, client: TestClient, data: dict
) -> None:
    model = script(
        app,
        call("get_record", kind="deal", id=9999),
        call("get_record", kind="me", id=1),
        call("get_timeline", kind="deal", id=0),
        call("search", q="a"),
        say(DONT_KNOW),
    )
    response = ask(client, "What's in deal 9999?")
    assert response.json()["reply"] == DONT_KNOW
    assert response.json()["proposed_change"] is None and response.json()["links"] == []
    missing, bad_kind, bad_id, short = tool_results(model)
    assert missing == {"error": "No record has that ID."}
    assert bad_kind["error"].startswith("kind must be one of")
    assert bad_id["error"].startswith("id must be")
    assert short == {"error": "q must be 2 to 200 characters."}


def test_R138_a_long_list_is_cut_to_50_with_the_full_count(app: FastAPI, client: TestClient) -> None:
    for n in range(55):
        client.post("/api/organizations", json={"name": f"Org {n:02}"})
    model = script(app, call("list_organizations"), say(TOO_MUCH))
    assert ask(client, "List every organization").json()["reply"] == TOO_MUCH
    (result,) = tool_results(model)
    assert result["total"] == 55 and len(result["items"]) == 50
    assert result["note"] == "Only the first 50 of 55 are here. Ask for a narrower question."


def test_R138_a_ninth_call_stops_with_the_narrower_question_message(
    app: FastAPI, client: TestClient, data: dict, tokens: list[str]
) -> None:
    script(app, *[call("get_dashboard")] * 9, say("Never said."))
    tokens.clear()
    started = time.perf_counter()
    response = ask(client, "Everything, please")
    assert response.status_code == 200
    assert response.json() == {"reply": TOO_MUCH, "links": [], "proposed_change": None}
    assert len(tokens) == 1 + 8  # the question and 8 reads, never a ninth (R138)
    assert time.perf_counter() - started < 1  # 8 inner calls, one connection at a time (REL-16)


def test_R138_a_model_that_goes_round_in_circles_stops_too(app: FastAPI, client: TestClient, data: dict) -> None:
    script(app, *[call("no_such_tool")] * 11)
    assert ask(client, "Loop").json()["reply"] == TOO_MUCH


def test_R137_SEC21_a_changing_method_or_another_path_is_refused_before_it_is_made(app: FastAPI) -> None:
    import asyncio

    reader = ApiReader(app, "token", "127.0.0.1:8000")
    for method, path in (
        ("POST", "/api/organizations"),
        ("PATCH", "/api/deals/1"),
        ("DELETE", "/api/deals/1"),
        ("POST", "/api/deals/1/move"),
        ("GET", "/api/test/sign-in"),
        ("GET", "/api/copilot/messages"),
        ("GET", "/api/copilot/status"),
        ("GET", "/api/me"),
        ("GET", "/api/deals/0"),
        ("GET", "/api/deals/1/move"),
        ("GET", "https://evil.example/api/deals"),
        ("GET", "/api/deals/../me"),
    ):
        with pytest.raises(ApiRefused):
            asyncio.run(reader.request(method, path))
    assert reader.calls == 0
    for path in ("/api/deals", "/api/activities", "/api/deals/7", "/api/contacts/3/timeline", "/api/dashboard"):
        assert is_read_path(path), path
    assert is_read_path("/api/organizations/2/delete-impact") and is_read_path("/api/search")
    assert not is_read_path("/api/activities/3")


def test_R138_the_reader_refuses_a_ninth_call(app: FastAPI, client: TestClient) -> None:
    import asyncio

    token = client.headers["authorization"].removeprefix("Bearer ")
    reader = ApiReader(app, token, "127.0.0.1:8000", max_calls=1)

    async def twice() -> None:
        assert (await reader.get("/api/dashboard"))[0] == 200
        await reader.get("/api/dashboard")

    with pytest.raises(TooManyCalls):
        asyncio.run(twice())


def test_SEC21_a_tool_the_copilot_doesnt_have_changes_nothing(
    app: FastAPI, client: TestClient, data: dict, engine: Engine
) -> None:
    before = _counts(engine)
    model = script(
        app,
        call("api_request", method="DELETE", path=f"/api/organizations/{data['acme']}"),
        call("delete_organization", id=data["acme"]),
        say("I can't do that."),
    )
    assert ask(client, "Delete Acme").status_code == 200
    assert [r["error"] for r in tool_results(model)] == [
        "There's no tool called api_request.",
        "There's no tool called delete_organization.",
    ]
    assert _counts(engine) == before


def test_R136_records_the_reply_names_are_links(app: FastAPI, client: TestClient, data: dict) -> None:
    script(app, call("list_deals", organization_id=data["acme"]), say("Acme fleet is in Negotiation for Acme Ltd."))
    links = ask(client, "Acme's deals?").json()["links"]
    assert {"kind": "deal", "id": data["fleet"], "name": "Acme fleet"} in links
    assert {"kind": "organization", "id": data["acme"], "name": "Acme Ltd"} in links
    assert all(link["name"] in "Acme fleet is in Negotiation for Acme Ltd." for link in links)  # only those it names


def test_R136_a_name_inside_a_longer_word_is_not_a_link(app: FastAPI, client: TestClient, data: dict) -> None:
    script(app, call("list_contacts"), say("Jo Parkinson called, and Kim Ode's note is new."))
    links = ask(client, "Who called?").json()["links"]
    assert [link["name"] for link in links if link["kind"] == "contact"] == ["Kim Ode"]


def test_R108_a_session_that_ends_mid_question_is_401(app: FastAPI, client: TestClient, data: dict) -> None:
    checker = app.state.token_checker
    real = checker.person
    calls = {"n": 0}

    def ends_after_the_first(token: str) -> Any:
        calls["n"] += 1
        if calls["n"] > 1:
            raise Unauthorized
        return real(token)

    checker.person = ends_after_the_first
    script(app, call("get_dashboard"), say("Never said."))
    response = ask(client, "Pipeline?")
    assert response.status_code == 401 and response.json()["error"]["code"] == "unauthorized"


def test_R143_a_change_result_and_earlier_messages_reach_the_model(app: FastAPI, client: TestClient) -> None:
    model = script(app, say("Noted."))
    earlier = [
        {"role": "user", "content": "Mark the Acme fleet deal as Lost"},
        {"role": "assistant", "content": "I can move it to Lost."},
        {"role": "change_result", "status": "failed", "summary": "Move Acme fleet to Lost.", "error_code": "not_found"},
    ]
    response = client.post("/api/copilot/messages", json={"messages": earlier})
    assert response.status_code == 200, response.text
    sent = model.received[0]
    assert sent[0]["role"] == "system" and "Answer only from what the tools return" in sent[0]["content"]
    assert "21 Nov 2026" in sent[0]["content"]  # today, from the app's clock
    assert sent[1:3] == [
        {"role": "user", "content": "Mark the Acme fleet deal as Lost"},
        {"role": "assistant", "content": "I can move it to Lost."},
    ]
    assert sent[3]["role"] == "user"
    assert "refused the change" in sent[3]["content"] and "not_found" in sent[3]["content"]
    assert "Move Acme fleet to Lost." in sent[3]["content"]
