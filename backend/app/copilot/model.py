"""The copilot's model: OpenRouter's chat completions API with tool calls, or a stand-in in test mode (ADR-032).

`ChatModel` is the one call the conversation loop needs. `OpenRouterModel` makes it over httpx, with the key only
in the request's `Authorization` header (SEC-19), one attempt, and a time limit from what's left of the question's
55 seconds (REL-15). `StandInModel` plays back a script of replies and tool calls, so the tests never call
OpenRouter (section 13.2). Every way the model can fail becomes one `CopilotFailed` (R146), with nothing of the
request in it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.copilot.formats import money

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
# 5 seconds under the browser's 60 (COPILOT_TIMEOUT_MS), so the browser gets the 502 with its reference (R146).
QUESTION_SECONDS = 55.0


class CopilotFailed(Exception):
    """The model couldn't answer: unreachable, refused, rate limited, too slow or unusable (R146, REL-15).

    The reason is a short word for the log, never the request, the reply or the key (SEC-19, SEC-22).
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ModelReply:
    """What the model said: text, or the tools it wants called, or both."""

    content: str | None
    tool_calls: tuple[ToolCall, ...] = ()


class ChatModel(Protocol):
    @property
    def name(self) -> str: ...

    async def complete(
        self, messages: Sequence[Mapping[str, Any]], tools: Sequence[Mapping[str, Any]], timeout_s: float
    ) -> ModelReply: ...


def _tool_calls(raw: Any) -> tuple[ToolCall, ...]:
    """The tool calls in a chat completions message. One that doesn't parse makes the reply unusable."""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise CopilotFailed("unusable_reply")
    calls: list[ToolCall] = []
    for item in raw:
        function = item.get("function") if isinstance(item, dict) else None
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            raise CopilotFailed("unusable_reply")
        try:
            arguments = json.loads(function.get("arguments") or "{}")
        except ValueError:
            raise CopilotFailed("unusable_reply") from None
        if not isinstance(arguments, dict):
            raise CopilotFailed("unusable_reply")
        calls.append(
            ToolCall(id=str(item.get("id") or f"call_{len(calls)}"), name=function["name"], arguments=arguments)
        )
    return tuple(calls)


def parse_reply(body: Any) -> ModelReply:
    """A chat completions response body as a ModelReply. A reply with no text and no tool call is unusable."""
    try:
        message = body["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise CopilotFailed("unusable_reply") from None
    if not isinstance(message, dict):
        raise CopilotFailed("unusable_reply")
    content = message.get("content")
    content = content.strip() if isinstance(content, str) and content.strip() else None
    calls = _tool_calls(message.get("tool_calls"))
    if content is None and not calls:
        raise CopilotFailed("unusable_reply")
    return ModelReply(content=content, tool_calls=calls)


class OpenRouterModel:
    """OpenRouter's chat completions API (section 8). `transport` is for the tests' mocked OpenRouter."""

    def __init__(self, api_key: str, model: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._api_key = api_key
        self._model = model
        self._transport = transport

    def __repr__(self) -> str:
        return f"OpenRouterModel(model={self._model!r})"  # never the key (SEC-19)

    @property
    def name(self) -> str:
        return self._model

    async def complete(
        self, messages: Sequence[Mapping[str, Any]], tools: Sequence[Mapping[str, Any]], timeout_s: float
    ) -> ModelReply:
        payload = {"model": self._model, "messages": list(messages), "tools": list(tools)}
        headers = {"Authorization": f"Bearer {self._api_key}", "X-Title": "Accountable"}
        try:
            async with httpx.AsyncClient(transport=self._transport, timeout=max(timeout_s, 0.1)) as client:
                response = await client.post(OPENROUTER_URL, json=payload, headers=headers)
        except httpx.TimeoutException:
            raise CopilotFailed("timeout") from None
        except httpx.HTTPError:
            # The error is dropped, not chained: it holds the request, and so the key (SEC-19).
            raise CopilotFailed("unreachable") from None
        if response.status_code == 429:
            raise CopilotFailed("rate_limited")
        if response.status_code != 200:
            raise CopilotFailed(f"status_{response.status_code}")
        try:
            body = response.json()
        except ValueError:
            raise CopilotFailed("unusable_reply") from None
        return parse_reply(body)


@dataclass
class StandInModel:
    """The tests' model (section 13.2): each call plays the next step of the script, and records what it was sent.

    A step is `{"say": "text"}` or `{"call": "tool name", "arguments": {...}}`. In a `say`, `{{a.b}}` is replaced by
    that value from the last tool result, and `{{a.b|money}}` writes it as money, so a test can prove a figure in
    the answer came from the API. `{"fail": true}` fails like OpenRouter being down. An empty script fails too.
    """

    script: list[dict[str, Any]] = field(default_factory=list)
    received: list[list[dict[str, Any]]] = field(default_factory=list)

    @property
    def name(self) -> str:
        return "stand-in"

    def set_script(self, steps: Sequence[Mapping[str, Any]]) -> None:
        self.script = [dict(step) for step in steps]
        self.received = []

    async def complete(
        self, messages: Sequence[Mapping[str, Any]], tools: Sequence[Mapping[str, Any]], timeout_s: float
    ) -> ModelReply:
        self.received.append([dict(m) for m in messages])
        if not self.script:
            raise CopilotFailed("script_empty")
        step = self.script.pop(0)
        if step.get("fail"):
            raise CopilotFailed("scripted_failure")
        if "call" in step:
            call = ToolCall(
                id=f"call_{len(self.received)}", name=str(step["call"]), arguments=dict(step.get("arguments") or {})
            )
            return ModelReply(content=None, tool_calls=(call,))
        return ModelReply(content=fill_template(str(step.get("say", "")), _last_tool_result(messages)))


def _last_tool_result(messages: Sequence[Mapping[str, Any]]) -> Any:
    for message in reversed(messages):
        if message.get("role") == "tool":
            try:
                return json.loads(str(message.get("content")))
            except ValueError:
                return None
    return None


def _lookup(data: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(data, list) and part.isdigit() and int(part) < len(data):
            data = data[int(part)]
        elif isinstance(data, dict) and part in data:
            data = data[part]
        else:
            return None
    return data


def fill_template(text: str, result: Any) -> str:
    """The stand-in's `{{path}}` and `{{path|money}}` placeholders, filled from a tool result."""
    out: list[str] = []
    rest = text
    while "{{" in rest and "}}" in rest.split("{{", 1)[1]:
        before, after = rest.split("{{", 1)
        placeholder, rest = after.split("}}", 1)
        path, _, fmt = placeholder.strip().partition("|")
        value = _lookup(result, path.strip())
        out.append(before)
        out.append(money(value) if fmt.strip() == "money" and isinstance(value, int) else str(value))
    out.append(rest)
    return "".join(out)
