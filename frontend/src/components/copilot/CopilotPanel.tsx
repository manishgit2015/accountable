import { X } from "lucide-react";
import { useEffect, useRef, useState, type Dispatch } from "react";
import { Link } from "react-router";

import { COPILOT_MESSAGES, copilotErrorMessage } from "../../api/copilot";
import { useAskCopilot, useCopilotStatus } from "../../api/queries";
import type { RecordLink } from "../../api/types";
import {
  conversationReducer,
  isSending,
  linkPath,
  linkSegments,
  QUESTION_MAX,
  toApiMessages,
  type Conversation,
  type ConversationAction,
  type Message,
} from "../../lib/copilot";
import { Button } from "../Button";
import { ChangeCard } from "./ChangeCard";

export const QUESTION_LABEL = "Ask about your organizations, contacts and deals";
export const EMPTY_LINE = "Ask a question about your data, or ask for a change.";
export const EXAMPLES = [
  "What's in the pipeline this month?",
  "Which follow-ups are overdue?",
  "Which deals are late?",
] as const;

/** An answer as text, never HTML (SEC-6), with the records it names as links to their pages (R136). */
function AnswerText({ text, links }: { text: string; links: RecordLink[] }) {
  return (
    <p className="copilot-answer-text">
      {linkSegments(text, links).map((segment, index) => {
        const path = "link" in segment ? linkPath(segment.link) : null;
        return path ? (
          <Link key={index} to={path}>
            {segment.text}
          </Link>
        ) : (
          <span key={index}>{segment.text}</span>
        );
      })}
    </p>
  );
}

function MessageView({ message, dispatch }: { message: Message; dispatch: Dispatch<ConversationAction> }) {
  if (message.role === "user") return <p className="copilot-question">{message.content}</p>;
  if (message.role === "change_result") return null; // told to the copilot, not shown (R143)
  return (
    <div className="copilot-answer">
      <AnswerText text={message.content} links={message.links} />
      {message.card && (
        <ChangeCard
          entry={message.card}
          onSending={() => dispatch({ type: "sending", id: message.id })}
          onSettled={(settlement) => dispatch({ type: "settle", id: message.id, ...settlement })}
          onCancel={() => dispatch({ type: "cancel" })}
        />
      )}
    </div>
  );
}

interface CopilotPanelProps {
  conversation: Conversation;
  dispatch: Dispatch<ConversationAction>;
  onClose: () => void;
}

/**
 * The copilot panel (R130–R136, R145, R146, section 3.9 Copilot panel): beside the page, not modal. The
 * conversation lives in the app (App.tsx), so closing the panel or moving to another page keeps it (R131, R132).
 */
export function CopilotPanel({ conversation, dispatch, onClose }: CopilotPanelProps) {
  const status = useCopilotStatus();
  const ask = useAskCopilot();
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLElement>(null);
  // Bumped by "New conversation", so an answer to a question asked before it is dropped.
  const generation = useRef(0);
  const notSetUp = status.data?.ready === false || error === COPILOT_MESSAGES.notSetUp;
  const working = ask.isPending;
  const changeSending = isSending(conversation);

  useEffect(() => {
    box.current?.focus();
  }, []);
  // Escape anywhere inside the panel closes it (R130). An open change card takes Escape first (R140).
  useEffect(() => {
    const element = panel.current;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    element?.addEventListener("keydown", onKey);
    return () => element?.removeEventListener("keydown", onKey);
  }, [onClose]);
  useEffect(() => {
    if (!working) box.current?.focus();
  }, [working]);
  // Keep the newest message in view. A block body: Chrome's scrollIntoView may return a promise, which an
  // expression body would hand React as its clean-up.
  useEffect(() => {
    void end.current?.scrollIntoView?.({ block: "end" });
  }, [conversation, working]);

  const send = (text: string) => {
    const question = text.trim();
    if (!question || question.length > QUESTION_MAX || working || notSetUp) return;
    const asked = generation.current;
    const action: ConversationAction = { type: "ask", question };
    const messages = toApiMessages(conversationReducer(conversation, action));
    setError(null);
    setDraft("");
    dispatch(action);
    ask.mutate(messages, {
      onSuccess: (reply) => {
        if (generation.current === asked) dispatch({ type: "answer", reply });
      },
      onError: (failure) => {
        if (generation.current !== asked) return;
        // R146: the question goes back in the box, to be sent again.
        dispatch({ type: "unask" });
        setDraft(question);
        setError(copilotErrorMessage(failure));
      },
    });
  };

  return (
    <aside className="copilot-panel" aria-label="Copilot" ref={panel}>
      <div className="copilot-head">
        <h2>Copilot</h2>
        <Button
          // While a confirmed change is being sent, the conversation stays, so its card shows Done. or the error
          // and the copilot is told (R140, R143).
          disabled={changeSending}
          onClick={() => {
            generation.current += 1;
            dispatch({ type: "clear" });
            setError(null);
            box.current?.focus();
          }}
        >
          New conversation
        </Button>
        <button type="button" className="icon-button" aria-label="Close copilot" onClick={onClose}>
          <X size={16} aria-hidden="true" />
        </button>
      </div>
      <div className="copilot-conversation" role="log" aria-live="polite" aria-label="Conversation">
        {notSetUp ? (
          <p className="copilot-note">{COPILOT_MESSAGES.notSetUp}</p>
        ) : (
          conversation.length === 0 &&
          !working && (
            <div className="copilot-empty">
              <p className="empty-line">{EMPTY_LINE}</p>
              <div className="copilot-examples">
                {EXAMPLES.map((example) => (
                  <Button key={example} onClick={() => send(example)}>
                    {example}
                  </Button>
                ))}
              </div>
            </div>
          )
        )}
        {conversation.map((message) => (
          <MessageView key={message.id} message={message} dispatch={dispatch} />
        ))}
        {working && <p className="copilot-working">Working on it…</p>}
        {error && !notSetUp && (
          <p className="copilot-error" role="alert">
            {error}
          </p>
        )}
        <div ref={end} />
      </div>
      <form
        className="copilot-ask"
        onSubmit={(event) => {
          event.preventDefault();
          send(draft);
        }}
      >
        <textarea
          ref={box}
          rows={1}
          aria-label={QUESTION_LABEL}
          placeholder={QUESTION_LABEL}
          maxLength={QUESTION_MAX}
          value={draft}
          disabled={working || notSetUp}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            // Enter sends, Shift+Enter starts a new line (R132).
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              send(draft);
            }
          }}
        />
        <Button type="submit" variant="primary" disabled={working || notSetUp || !draft.trim()}>
          Ask
        </Button>
      </form>
    </aside>
  );
}
