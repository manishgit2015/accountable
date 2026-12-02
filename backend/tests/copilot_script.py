"""Helpers for the copilot's tests (section 13.2): a small data set, asking a question, and a mocked OpenRouter.

The tests never call OpenRouter. They script the stand-in model (`app.state.copilot_model`), or give
OpenRouterModel an httpx MockTransport that records every request it would have sent.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.copilot.model import StandInModel


def stand_in(app: FastAPI) -> StandInModel:
    model = app.state.copilot_model
    assert isinstance(model, StandInModel)
    return model


def script(app: FastAPI, *steps: dict[str, Any]) -> StandInModel:
    model = stand_in(app)
    model.set_script(list(steps))
    return model


def say(text: str) -> dict[str, Any]:
    return {"say": text}


def call(tool: str, **arguments: Any) -> dict[str, Any]:
    return {"call": tool, "arguments": arguments}


def ask(client: TestClient, question: str, *earlier: dict[str, Any]) -> httpx.Response:
    return client.post("/api/copilot/messages", json={"messages": [*earlier, {"role": "user", "content": question}]})


def tool_results(model: StandInModel) -> list[Any]:
    """Every tool result the stand-in was given, in order, as the JSON the model would read."""
    last = model.received[-1] if model.received else []
    return [json.loads(m["content"]) for m in last if m.get("role") == "tool"]


def crm(client: TestClient) -> dict[str, int]:
    """Acme Ltd with two contacts and three deals (one late), Beta Co with one, and a follow-up."""
    ids: dict[str, int] = {}
    ids["acme"] = client.post("/api/organizations", json={"name": "Acme Ltd", "industry": "Logistics"}).json()["id"]
    ids["beta"] = client.post("/api/organizations", json={"name": "Beta Co"}).json()["id"]
    ids["jo"] = client.post("/api/contacts", json={"name": "Jo Park", "organization_id": ids["acme"]}).json()["id"]
    ids["kim"] = client.post("/api/contacts", json={"name": "Kim Ode", "organization_id": ids["beta"]}).json()["id"]

    def deal(name: str, org: str, contact: str, stage: str, value: int, close: str) -> int:
        body = {"name": name, "organization_id": ids[org], "contact_id": ids[contact], "stage": stage}
        response = client.post("/api/deals", json={**body, "value": value, "close_date": close})
        assert response.status_code == 201, response.text
        return response.json()["id"]

    ids["fleet"] = deal("Acme fleet", "acme", "jo", "negotiation", 48000, "2026-12-15")
    ids["pilot"] = deal("Acme pilot", "acme", "jo", "proposal", 12500, "2026-11-01")  # late on 21 Nov
    ids["top"] = deal("Acme top", "acme", "jo", "lost", 1000, "2026-10-01")
    ids["beta_deal"] = deal("Beta rollout", "beta", "kim", "new", 9000, "2027-01-31")
    response = client.post(
        "/api/activities",
        json={
            "type": "call",
            "description": "Call Jo about the fleet",
            "contact_id": ids["jo"],
            "follow_up_date": "2026-11-20",
        },
    )
    ids["follow_up"] = response.json()["id"]
    return ids


@dataclass
class MockOpenRouter:
    """An httpx MockTransport standing in for OpenRouter: replies with `respond`, and keeps every request."""

    respond: Callable[[httpx.Request], httpx.Response]
    requests: list[httpx.Request] = field(default_factory=list)

    def transport(self) -> httpx.MockTransport:
        def handle(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return self.respond(request)

        return httpx.MockTransport(handle)


def completion(content: str | None = None, tool_calls: list[dict[str, Any]] | None = None) -> httpx.Response:
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    return httpx.Response(200, json={"choices": [{"message": message}]})
