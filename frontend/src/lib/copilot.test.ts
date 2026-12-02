// The conversation for the visit (R132, R140, R141) and the browser's own check of a proposed change (SEC-21).
import { describe, expect, it } from "vitest";

import type { CopilotReply, ProposedChange } from "../api/types";
import {
  conversationReducer,
  isAllowedChange,
  isSending,
  linkPath,
  linkSegments,
  MAX_MESSAGES,
  openCard,
  toApiMessages,
  type Conversation,
  type ConversationAction,
} from "./copilot";

const MOVE: ProposedChange = {
  kind: "move",
  summary: "Move Acme fleet from Negotiation to Lost.",
  record: { kind: "deal", id: 7, name: "Acme fleet" },
  fields: [{ label: "Stage", before: "Negotiation", after: "Lost" }],
  deleteImpact: null,
  request: { method: "POST", path: "/api/deals/7/move", body: { stage: "lost", beforeId: null, afterId: 31 } },
};

function reply(text: string, change: ProposedChange | null = null): CopilotReply {
  return { reply: text, links: [], proposedChange: change };
}

function run(...actions: ConversationAction[]): Conversation {
  return actions.reduce(conversationReducer, [] as Conversation);
}

describe("the conversation", () => {
  it("R132 keeps questions and answers in order, and sends them as the API takes them", () => {
    const conversation = run({ type: "ask", question: "Deals?" }, { type: "answer", reply: reply("Four.") });
    expect(toApiMessages(conversation)).toEqual([
      { role: "user", content: "Deals?" },
      { role: "assistant", content: "Four." },
    ]);
  });

  it("keeps at most 40 messages, dropping the oldest", () => {
    let conversation: Conversation = [];
    for (let n = 0; n < 25; n++) {
      conversation = conversationReducer(conversation, { type: "ask", question: `Q${n}` });
      conversation = conversationReducer(conversation, { type: "answer", reply: reply(`A${n}`) });
    }
    expect(conversation).toHaveLength(MAX_MESSAGES);
    expect(toApiMessages(conversation)[0]).toEqual({ role: "user", content: "Q5" });
    expect(toApiMessages(conversation).at(-1)).toEqual({ role: "assistant", content: "A24" });
  });

  it("clears on New conversation, but not while a confirmed change is sending", () => {
    expect(run({ type: "ask", question: "Hi" }, { type: "clear" })).toEqual([]);
    const asked = run({ type: "ask", question: "Lose it" }, { type: "answer", reply: reply("Ready.", MOVE) });
    const sending = conversationReducer(asked, { type: "sending", id: openCard(asked)?.id ?? 0 });
    expect(isSending(sending)).toBe(true);
    expect(conversationReducer(sending, { type: "clear" })).toBe(sending);
  });

  it("R146 takes a failed question back out", () => {
    expect(run({ type: "ask", question: "Hi" }, { type: "unask" })).toEqual([]);
    expect(run({ type: "unask" })).toEqual([]);
  });

  it("R140 a new question cancels an open card, and the copilot is told", () => {
    const conversation = run(
      { type: "ask", question: "Mark it Lost" },
      { type: "answer", reply: reply("I can move it.", MOVE) },
      { type: "ask", question: "Actually, what is late?" },
    );
    const answer = conversation.find((m) => m.role === "assistant");
    expect(answer?.role === "assistant" && answer.card?.state).toBe("cancelled");
    expect(openCard(conversation)).toBeNull();
    expect(toApiMessages(conversation).slice(-2)).toEqual([
      { role: "change_result", status: "cancelled", summary: MOVE.summary, errorCode: null },
      { role: "user", content: "Actually, what is late?" },
    ]);
  });

  it("R143 a settled card adds its result for the next question", () => {
    let conversation = run({ type: "ask", question: "Lose it" }, { type: "answer", reply: reply("Ready.", MOVE) });
    const id = openCard(conversation)?.id ?? 0;
    conversation = conversationReducer(conversation, { type: "sending", id });
    expect(openCard(conversation)?.card?.state).toBe("sending");
    conversation = conversationReducer(conversation, {
      type: "settle",
      id,
      status: "failed",
      error: "No.",
      errorCode: "not_found",
    });
    expect(toApiMessages(conversation).at(-1)).toEqual({
      role: "change_result",
      status: "failed",
      summary: MOVE.summary,
      errorCode: "not_found",
    });
    // A card that's settled can't be cancelled, and an unknown one can't be settled.
    expect(conversationReducer(conversation, { type: "cancel" })).toBe(conversation);
    expect(conversationReducer(conversation, { type: "settle", id: 999, status: "done" })).toBe(conversation);
  });
});

describe("isAllowedChange (SEC-21)", () => {
  it("accepts each changing endpoint of sections 5.3 and 5.4", () => {
    for (const [method, path] of [
      ["POST", "/api/organizations"],
      ["POST", "/api/contacts"],
      ["POST", "/api/deals"],
      ["POST", "/api/activities"],
      ["PATCH", "/api/organizations/1"],
      ["PATCH", "/api/activities/12"],
      ["DELETE", "/api/contacts/3"],
      ["DELETE", "/api/deals/40"],
      ["POST", "/api/deals/7/move"],
    ]) {
      expect(isAllowedChange({ method, path, body: null }), `${method} ${path}`).toBe(true);
    }
  });

  it("refuses the test endpoints, other methods, other sites and paths without an ID", () => {
    for (const request of [
      { method: "DELETE", path: "/api/test/sign-in", body: null },
      { method: "POST", path: "/api/test/copilot-script", body: {} },
      { method: "POST", path: "/api/copilot/messages", body: {} },
      { method: "DELETE", path: "/api/deals", body: null },
      { method: "PATCH", path: "/api/deals/0", body: {} },
      { method: "PUT", path: "/api/deals/1", body: {} },
      { method: "GET", path: "/api/deals/1", body: null },
      { method: "DELETE", path: "https://evil.example/api/deals/1", body: null },
      { method: "DELETE", path: "//evil.example/api/deals/1", body: null },
      { method: "POST", path: "/api/deals/1/move", body: [1] },
      { method: "POST", path: "/api/organizations/1/move", body: {} },
      { path: "/api/deals" },
      null,
      "DELETE /api/deals/1",
    ]) {
      expect(isAllowedChange(request), JSON.stringify(request)).toBe(false);
    }
  });
});

describe("record links (R136)", () => {
  const fleet = { kind: "deal" as const, id: 7, name: "Acme fleet" };
  const acme = { kind: "organization" as const, id: 3, name: "Acme" };
  const call = { kind: "activity" as const, id: 9, name: "Call" };

  it("splits an answer into text and the names it links, longest first", () => {
    expect(linkSegments("Acme fleet is with Acme. Call them.", [fleet, acme, call])).toEqual([
      { text: "Acme fleet", link: fleet },
      { text: " is with " },
      { text: "Acme", link: acme },
      { text: ". Call them." },
    ]);
    expect(linkSegments("Nothing here.", [])).toEqual([{ text: "Nothing here." }]);
  });

  it("links a name only as whole words, not inside a longer word", () => {
    const ann = { kind: "contact" as const, id: 4, name: "Ann" };
    expect(linkSegments("Annual support plan, for Ann.", [ann])).toEqual([
      { text: "Annual support plan, for " },
      { text: "Ann", link: ann },
      { text: "." },
    ]);
    expect(linkSegments("Joanne and Ann2 are new.", [ann])).toEqual([{ text: "Joanne and Ann2 are new." }]);
  });

  it("links records to their pages, and activities to nothing", () => {
    expect(linkPath(fleet)).toBe("/deals/7");
    expect(linkPath({ kind: "contact", id: 2, name: "Jo" })).toBe("/contacts/2");
    expect(linkPath(call)).toBeNull();
  });
});
