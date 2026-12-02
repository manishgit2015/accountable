"""One copilot question (section 5.7): the instructions, the conversation, the model, its tool calls, and the reply.

The loop asks the model, runs the tools it asks for through the API (at most 8 calls, R138), keeps at most one
proposed change (R141), and builds the reply with the records it names as links (R136). It holds no database
connection while it waits on the model (REL-16), and it logs one line per question with no question, reply or
result in it (SEC-22).
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.copilot.api import ApiReader, ApiRefused, TooManyCalls
from app.copilot.changes import Changes
from app.copilot.instructions import TOO_MUCH, instructions
from app.copilot.model import QUESTION_SECONDS, ChatModel, CopilotFailed, ToolCall
from app.copilot.tools import CHANGE_TOOL_NAMES, TOOLS, Reads, ToolProblem
from app.logging import current_request_id, log

# More model turns than API calls would only be the model going round in circles.
MAX_TURNS = 10
REPLY_MAX = 8000
LINK_KINDS = ("organization", "contact", "deal")


def names_in(name: str, text: str) -> bool:
    """Whether `name` appears in `text` as whole words: "Ann" isn't in "Annual support plan" (R136)."""
    return re.search(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", text) is not None


CHANGE_RESULTS = {
    "done": "The person confirmed the change card and the change was made",
    "cancelled": "The person cancelled the change card, so nothing was changed",
    "failed": "The person confirmed the change card, but Accountable refused the change, so nothing was changed",
}


def model_messages(conversation: Sequence[Mapping[str, Any]], system: str) -> list[dict[str, Any]]:
    """The conversation in chat completions form. A change result is told to the model in plain words (R143)."""
    messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for message in conversation:
        if message["role"] == "change_result":
            code = f" (error: {message['error_code']})" if message.get("error_code") else ""
            text = f"[{CHANGE_RESULTS[message['status']]}{code}: {message['summary']}]"
            messages.append({"role": "user", "content": text})
        else:
            messages.append({"role": message["role"], "content": message["content"]})
    return messages


def _assistant_calls(calls: Sequence[ToolCall]) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": json.dumps(c.arguments)}}
            for c in calls
        ],
    }


@dataclass
class Question:
    """The state of one question while it's answered."""

    model: ChatModel
    reader: ApiReader
    now: datetime
    started: float = field(default_factory=time.monotonic)
    model_seconds: float = 0.0
    proposed: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        self.reads = Reads(self.reader)
        self.changes = Changes(self.reads, self.now)

    async def ask(self, messages: list[dict[str, Any]]) -> Any:
        remaining = QUESTION_SECONDS - (time.monotonic() - self.started)
        if remaining <= 0:
            raise CopilotFailed("timeout")
        started = time.monotonic()
        try:
            return await self.model.complete(messages, TOOLS, remaining)
        finally:
            self.model_seconds += time.monotonic() - started

    async def run_tool(self, call: ToolCall) -> Any:
        """One tool's result for the model. A refusal is a result too, so the model can say what went wrong."""
        try:
            if self.reads.handles(call.name):
                return await self.reads.run(call.name, call.arguments)
            if call.name not in CHANGE_TOOL_NAMES:
                return {"error": f"There's no tool called {call.name}."}
            if self.proposed is not None:
                return {"error": "Only one change per reply. Say the next one comes after this one is settled."}
            self.proposed = await self.changes.propose(call.name, call.arguments)
            return {
                "proposed": self.proposed["summary"],
                "note": "The person sees a change card and must confirm it. Nothing has changed yet.",
            }
        except ToolProblem as problem:
            return {"error": str(problem)}
        except ApiRefused:
            return {"error": "That call isn't allowed."}

    def reply(self, text: str | None) -> dict[str, Any]:
        if not text or not text.strip():
            raise CopilotFailed("unusable_reply")
        text = text.strip()[:REPLY_MAX]
        links = [
            {"kind": kind, "id": record_id, "name": name}
            for (kind, record_id), name in self.reads.seen.items()
            if kind in LINK_KINDS and name and names_in(name, text)
        ]
        record = (self.proposed or {}).get("record")
        if (
            record
            and record["kind"] in LINK_KINDS
            and not any((link["kind"], link["id"]) == (record["kind"], record["id"]) for link in links)
        ):
            links.append(dict(record))
        return {"reply": text, "links": links, "proposed_change": self.proposed}


async def answer(
    conversation: Sequence[Mapping[str, Any]], model: ChatModel, reader: ApiReader, now: datetime
) -> dict[str, Any]:
    """Answer the last message of the conversation (section 5.7). Raises CopilotFailed when the model can't."""
    question = Question(model=model, reader=reader, now=now)
    outcome = "failed"
    try:
        result = await _loop(question, model_messages(conversation, instructions(now.date())))
        outcome = "too_many_calls" if result["reply"] == TOO_MUCH else "answered"
        return result
    finally:
        log.info(
            "copilot id=%s api_calls=%s model_ms=%s change_proposed=%s outcome=%s",
            current_request_id(),
            reader.calls,
            round(question.model_seconds * 1000),
            "yes" if question.proposed and outcome == "answered" else "no",
            outcome,
        )


async def _loop(question: Question, messages: list[dict[str, Any]]) -> dict[str, Any]:
    for _ in range(MAX_TURNS):
        reply = await question.ask(messages)
        if not reply.tool_calls:
            return question.reply(reply.content)
        messages.append(_assistant_calls(reply.tool_calls))
        for call in reply.tool_calls:
            try:
                result = await question.run_tool(call)
            except TooManyCalls:
                question.proposed = None
                return question.reply(TOO_MUCH)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
    question.proposed = None
    return question.reply(TOO_MUCH)
