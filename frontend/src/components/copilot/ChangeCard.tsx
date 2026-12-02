import { ArrowRight } from "lucide-react";
import { useEffect, useRef } from "react";
import { Link } from "react-router";

import { ApiError } from "../../api/client";
import { useSendChange } from "../../api/queries";
import type { RecordKind, RecordLink } from "../../api/types";
import { isAllowedChange, linkPath, type ChangeCardEntry } from "../../lib/copilot";
import { Button } from "../Button";
import { deleteTitle, impactText } from "../ConfirmDialog";

export const CANCELLED = "Cancelled. Nothing was changed.";
export const NOT_ALLOWED = "This change isn't one Accountable allows. Nothing was changed.";

const NOUNS: Record<string, string> = {
  organizations: "organization",
  contacts: "contact",
  deals: "deal",
  activities: "activity",
};

function noun(path: string): string {
  return NOUNS[path.split("/")[2] ?? ""] ?? "record";
}

export interface Settlement {
  status: "done" | "failed";
  error?: string;
  errorCode?: string | null;
  link?: RecordLink | null;
}

/** The card's message for a refused change (R143, R144, R48), with the field messages and the reference. */
export function changeErrorMessage(error: unknown, what: string): string {
  if (!(error instanceof ApiError)) return `Couldn't save the ${what}. Check the app is still running and try again.`;
  if (error.status === 404) return `This ${what} no longer exists`; // R56, R144
  if (error.code === "validation_failed") {
    const fields = Object.values(error.fields);
    return [`Couldn't save the ${what}. Check the highlighted fields.`, ...fields].join(" ");
  }
  return error.reference ? `${error.message} ${error.reference}` : error.message;
}

/** The record to link to once done: the one created (from the API's answer), or the one changed. */
function doneLink(entry: ChangeCardEntry, result: unknown): RecordLink | null {
  const { change } = entry;
  if (change.kind === "delete") return null;
  if (change.kind === "create") {
    const kind = noun(change.request.path);
    const created = result as { id?: unknown; name?: unknown } | undefined;
    if (kind === "activity" || typeof created?.id !== "number" || typeof created.name !== "string") return null;
    return { kind: kind as RecordKind, id: created.id, name: created.name };
  }
  return change.record;
}

function isFigure(value: string): boolean {
  return /[0-9$%]/.test(value);
}

function Value({ value }: { value: string | null }) {
  if (value === null) return <span className="muted">None</span>;
  return <span className={isFigure(value) ? "num" : undefined}>{value}</span>;
}

interface ChangeCardProps {
  entry: ChangeCardEntry;
  onSending: () => void;
  onSettled: (settlement: Settlement) => void;
  onCancel: () => void;
}

/**
 * A change the copilot proposes (R140–R144, section 3.9 Change card). Nothing is sent until "Confirm" (or
 * "Delete") is pressed; then the browser sends the one request itself, through src/api/, once (R143, REL-5).
 */
export function ChangeCard({ entry, onSending, onSettled, onCancel }: ChangeCardProps) {
  const send = useSendChange();
  const { change, state } = entry;
  const sent = useRef(false);
  const card = useRef<HTMLElement>(null);
  // Escape on an open card cancels it, and goes no further, so the panel stays open (R140).
  useEffect(() => {
    const element = card.current;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && state === "open") {
        event.stopPropagation();
        onCancel();
      }
    };
    element?.addEventListener("keydown", onKey);
    return () => element?.removeEventListener("keydown", onKey);
  }, [state, onCancel]);
  const isDelete = change.kind === "delete";
  const what = change.record?.kind ?? noun(change.request.path);

  const confirm = () => {
    if (sent.current || state !== "open") return;
    sent.current = true;
    // SEC-21: checked again here, whatever the backend said, before anything is sent.
    if (!isAllowedChange(change.request)) {
      onSettled({ status: "failed", error: NOT_ALLOWED, errorCode: "not_allowed" });
      return;
    }
    onSending();
    send.mutate(change.request, {
      onSuccess: (result) => onSettled({ status: "done", link: doneLink(entry, result) }),
      onError: (error) =>
        onSettled({
          status: "failed",
          error: changeErrorMessage(error, what),
          errorCode: error instanceof ApiError ? error.code : null,
        }),
    });
  };

  const title =
    isDelete && change.record && change.record.kind !== "activity" ? deleteTitle(change.record.name) : change.summary;
  const description =
    isDelete && change.record && change.record.kind !== "activity" && change.deleteImpact
      ? impactText(change.record.kind, change.deleteImpact)
      : isDelete
        ? "This can't be undone."
        : null;

  return (
    <section className="change-card" aria-label={`Change: ${change.summary}`} ref={card}>
      <p className="change-card-summary">{title}</p>
      {description && <p className="change-card-description">{description}</p>}
      {change.fields.length > 0 && (
        <dl className="change-card-fields">
          {change.fields.map((field) => (
            <div key={field.label} className="change-card-field">
              <dt>{field.label}</dt>
              <dd>
                <Value value={field.before} />
                <ArrowRight size={14} aria-hidden="true" />
                <span className="visually-hidden"> becomes </span>
                <Value value={field.after} />
              </dd>
            </div>
          ))}
        </dl>
      )}
      <ChangeCardFoot entry={entry} isDelete={isDelete} onCancel={onCancel} onConfirm={confirm} />
    </section>
  );
}

function ChangeCardFoot({
  entry,
  isDelete,
  onCancel,
  onConfirm,
}: {
  entry: ChangeCardEntry;
  isDelete: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const { state } = entry;
  if (state === "done") {
    const path = entry.doneLink ? linkPath(entry.doneLink) : null;
    return (
      <p className="change-card-done" role="status">
        Done.{" "}
        {entry.doneLink && path && (
          <Link to={path} className="change-card-link">
            {entry.doneLink.name}
          </Link>
        )}
      </p>
    );
  }
  if (state === "cancelled") return <p className="change-card-cancelled">{CANCELLED}</p>;
  if (state === "failed") {
    return (
      <p className="change-card-error" role="alert">
        {entry.error}
      </p>
    );
  }
  const sending = state === "sending";
  return (
    <div className="change-card-actions">
      <Button onClick={onCancel} disabled={sending}>
        Cancel
      </Button>
      <Button variant={isDelete ? "destructive" : "primary"} onClick={onConfirm} disabled={sending}>
        {sending ? (isDelete ? "Deleting..." : "Saving...") : isDelete ? "Delete" : "Confirm"}
      </Button>
    </div>
  );
}
