// The copilot's conversation for the visit (R132, ADR-031), and the browser's own check of a proposed change
// (SEC-21). Pure functions: the panel keeps the state, so a reload, signing out or the session ending (which
// unmount the signed-in app) clears it, and nothing is stored anywhere.
import type { ChangeRequest, CopilotApiMessage, CopilotReply, ProposedChange, RecordLink } from "../api/types";

/** At most this many messages are kept and sent; the oldest go first (section 5.7). */
export const MAX_MESSAGES = 40;
export const QUESTION_MAX = 2000;

export type CardState = "open" | "sending" | "done" | "cancelled" | "failed";

export interface ChangeCardEntry {
  change: ProposedChange;
  state: CardState;
  /** The API's message when the confirmed change was refused (R143). */
  error?: string;
  /** The record to link to once done: the one changed, or the one created. */
  doneLink?: RecordLink | null;
}

export type Message =
  | { id: number; role: "user"; content: string }
  | { id: number; role: "assistant"; content: string; links: RecordLink[]; card: ChangeCardEntry | null }
  | {
      id: number;
      role: "change_result";
      status: "done" | "cancelled" | "failed";
      summary: string;
      errorCode: string | null;
    };

export type Conversation = Message[];

export type ConversationAction =
  | { type: "ask"; question: string }
  | { type: "unask" }
  | { type: "answer"; reply: CopilotReply }
  | { type: "sending"; id: number }
  | {
      type: "settle";
      id: number;
      status: "done" | "failed";
      error?: string;
      errorCode?: string | null;
      link?: RecordLink | null;
    }
  | { type: "cancel" }
  | { type: "clear" };

let nextId = 1;

function keepLast(messages: Conversation): Conversation {
  return messages.length > MAX_MESSAGES ? messages.slice(messages.length - MAX_MESSAGES) : messages;
}

/** The open change card, if there is one: only the newest answer's card can be open (R141). */
export function openCard(conversation: Conversation): (Message & { role: "assistant" }) | null {
  for (const message of conversation) {
    if (
      message.role === "assistant" &&
      message.card &&
      (message.card.state === "open" || message.card.state === "sending")
    )
      return message;
  }
  return null;
}

/** Whether a confirmed change is on its way to the API: it can't be cancelled, and the conversation can't be cleared. */
export function isSending(conversation: Conversation): boolean {
  return openCard(conversation)?.card?.state === "sending";
}

function cancelOpen(conversation: Conversation): Conversation {
  const open = openCard(conversation);
  if (!open?.card || open.card.state !== "open") return conversation;
  const card = open.card;
  return [
    ...conversation.map((m) => (m.id === open.id ? { ...open, card: { ...card, state: "cancelled" as const } } : m)),
    { id: nextId++, role: "change_result", status: "cancelled", summary: card.change.summary, errorCode: null },
  ];
}

function settle(conversation: Conversation, action: ConversationAction & { type: "settle" }): Conversation {
  const target = conversation.find((m) => m.id === action.id);
  if (target?.role !== "assistant" || !target.card) return conversation;
  const card: ChangeCardEntry = {
    ...target.card,
    state: action.status,
    error: action.error,
    doneLink: action.link ?? null,
  };
  return [
    ...conversation.map((m) => (m.id === action.id ? { ...target, card } : m)),
    {
      id: nextId++,
      role: "change_result",
      status: action.status,
      summary: card.change.summary,
      errorCode: action.errorCode ?? null,
    },
  ];
}

export function conversationReducer(conversation: Conversation, action: ConversationAction): Conversation {
  switch (action.type) {
    case "ask":
      // A new question cancels an open card: nothing was changed (R140).
      return keepLast([...cancelOpen(conversation), { id: nextId++, role: "user", content: action.question }]);
    case "unask": {
      const last = conversation[conversation.length - 1];
      return last?.role === "user" ? conversation.slice(0, -1) : conversation;
    }
    case "answer": {
      const { reply, links, proposedChange } = action.reply;
      const card = proposedChange ? { change: proposedChange, state: "open" as const } : null;
      return keepLast([...conversation, { id: nextId++, role: "assistant", content: reply, links, card }]);
    }
    case "sending":
      return conversation.map((m) =>
        m.id === action.id && m.role === "assistant" && m.card ? { ...m, card: { ...m.card, state: "sending" } } : m,
      );
    case "settle":
      return keepLast(settle(conversation, action));
    case "cancel":
      return keepLast(cancelOpen(conversation));
    case "clear":
      // Not while a confirmed change is being sent: its result must reach the card and the copilot (R143).
      return isSending(conversation) ? conversation : [];
  }
}

/** The conversation as the API takes it, oldest first, at most MAX_MESSAGES (section 5.7). */
export function toApiMessages(conversation: Conversation): CopilotApiMessage[] {
  return conversation
    .slice(-MAX_MESSAGES)
    .map((m) =>
      m.role === "change_result"
        ? { role: "change_result", status: m.status, summary: m.summary, errorCode: m.errorCode }
        : { role: m.role, content: m.content },
    );
}

const RESOURCE = "(organizations|contacts|deals|activities)";
const ID = "[1-9][0-9]*";
const ALLOWED: readonly [ChangeRequest["method"], RegExp][] = [
  ["POST", new RegExp(`^/api/${RESOURCE}$`)],
  ["PATCH", new RegExp(`^/api/${RESOURCE}/${ID}$`)],
  ["DELETE", new RegExp(`^/api/${RESOURCE}/${ID}$`)],
  ["POST", new RegExp(`^/api/deals/${ID}/move$`)],
];

/**
 * SEC-21: the browser's own check before it sends a confirmed change. Only one changing endpoint of
 * sections 5.3 and 5.4 on this site: never a test endpoint, another method, another site, or a path without an ID.
 */
export function isAllowedChange(request: unknown): request is ChangeRequest {
  if (typeof request !== "object" || request === null) return false;
  const { method, path, body } = request as Record<string, unknown>;
  if (typeof method !== "string" || typeof path !== "string") return false;
  if (body !== null && body !== undefined && (typeof body !== "object" || Array.isArray(body))) return false;
  return ALLOWED.some(([m, pattern]) => m === method && pattern.test(path));
}

const PAGES: Record<string, string> = { organization: "/organizations", contact: "/contacts", deal: "/deals" };

/** The page a record link goes to (R136). Activities have no page of their own. */
export function linkPath(link: RecordLink): string | null {
  const base = PAGES[link.kind];
  return base ? `${base}/${link.id}` : null;
}

export type Segment = { text: string } | { text: string; link: RecordLink };

/** An answer split into plain text and the record names it gives as links, longest name first (R136). */
const WORD_CHAR = /[\p{L}\p{N}]/u;

/** Where `name` first appears in `text` as whole words (not "Ann" inside "Annual"), or -1. */
export function wholeWordIndex(text: string, name: string): number {
  for (let at = text.indexOf(name); at >= 0; at = text.indexOf(name, at + 1)) {
    const before = text[at - 1] ?? "";
    const after = text[at + name.length] ?? "";
    if (!WORD_CHAR.test(before) && !WORD_CHAR.test(after)) return at;
  }
  return -1;
}

export function linkSegments(text: string, links: RecordLink[]): Segment[] {
  const usable = links.filter((l) => l.name && linkPath(l)).sort((a, b) => b.name.length - a.name.length);
  const segments: Segment[] = [];
  let rest = text;
  while (rest) {
    let best: { at: number; link: RecordLink } | null = null;
    for (const link of usable) {
      const at = wholeWordIndex(rest, link.name);
      if (at >= 0 && (best === null || at < best.at)) best = { at, link };
    }
    if (!best) {
      segments.push({ text: rest });
      break;
    }
    if (best.at > 0) segments.push({ text: rest.slice(0, best.at) });
    segments.push({ text: best.link.name, link: best.link });
    rest = rest.slice(best.at + best.link.name.length);
  }
  return segments;
}
