// V-F15: change cards (R140–R144, SEC-21, REL-5): what the card shows, nothing sent until Confirm, one request
// on a double-click, the browser's own check of the request, Done, Cancelled and the API's error, the destructive
// Delete with R30's counts, a new question cancelling an open card, and the result told to the copilot.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App } from "../../App";
import { fakeApi, json, renderPage, type FakeRoute } from "../../test/app";
import { NOT_ALLOWED } from "./ChangeCard";

afterEach(() => vi.unstubAllGlobals());

const MOVE = {
  kind: "move",
  summary: "Move Acme fleet from Negotiation to Lost.",
  record: { kind: "deal", id: 7, name: "Acme fleet" },
  fields: [
    { label: "Stage", before: "Negotiation", after: "Lost" },
    { label: "Probability", before: "70%", after: "0%" },
    { label: "Close date", before: "15 Dec 2026", after: "21 Nov 2026" },
  ],
  delete_impact: null,
  request: { method: "POST", path: "/api/deals/7/move", body: { stage: "lost", before_id: null, after_id: 31 } },
};

const DELETE_ORG = {
  kind: "delete",
  summary: "Delete Acme Ltd?",
  record: { kind: "organization", id: 3, name: "Acme Ltd" },
  fields: [],
  delete_impact: { contacts_kept: 4, deals_kept: 3 },
  request: { method: "DELETE", path: "/api/organizations/3", body: null },
};

function proposing(change: object, routes: Record<string, FakeRoute> = {}) {
  const replies = [
    { reply: "I can do that once you confirm.", links: [], proposed_change: change },
    { reply: "Noted.", links: [], proposed_change: null },
  ];
  let n = 0;
  const sent = fakeApi({
    "GET /api/copilot/status": { ready: true },
    "POST /api/copilot/messages": () => json(200, replies[Math.min(n++, 1)]),
    ...routes,
  });
  renderPage(<App />, { at: "/pipeline" });
  fireEvent.click(screen.getByRole("button", { name: "Copilot" }));
  const panel = screen.getByRole("complementary", { name: "Copilot" });
  fireEvent.change(within(panel).getByRole("textbox"), { target: { value: "Mark the Acme fleet deal as Lost" } });
  fireEvent.click(within(panel).getByRole("button", { name: "Ask" }));
  return { sent, panel };
}

async function card(panel: HTMLElement): Promise<HTMLElement> {
  return within(panel).findByRole("region", { name: /^Change:/ });
}

function changes(sent: ReturnType<typeof fakeApi>) {
  return sent.filter((r) => r.method !== "GET" && r.url !== "/api/copilot/messages");
}

function lastConversation(sent: ReturnType<typeof fakeApi>) {
  const asks = sent.filter((r) => r.url === "/api/copilot/messages");
  return (asks.at(-1)?.body as { messages: unknown[] }).messages;
}

async function askAgain(panel: HTMLElement, text: string) {
  fireEvent.change(within(panel).getByRole("textbox"), { target: { value: text } });
  fireEvent.click(within(panel).getByRole("button", { name: "Ask" }));
  await within(panel).findByText("Noted.");
}

describe("a change card", () => {
  it("R140 shows the summary and each field now and after, and sends nothing until Confirm", async () => {
    const { sent, panel } = proposing(MOVE, { "POST /api/deals/7/move": { deal: {}, renumbered: [] } });
    const shown = await card(panel);
    expect(within(shown).getByText("Move Acme fleet from Negotiation to Lost.")).toBeInTheDocument();
    const rows = within(shown)
      .getAllByRole("definition")
      .map((dd) => dd.textContent);
    expect(rows).toEqual(["Negotiation becomes Lost", "70% becomes 0%", "15 Dec 2026 becomes 21 Nov 2026"]);
    expect(within(shown).getByText("70%")).toHaveClass("num");
    expect(changes(sent)).toHaveLength(0);

    const confirm = within(shown).getByRole("button", { name: "Confirm" });
    expect(confirm).toHaveClass("btn-primary");
    fireEvent.click(confirm);
    fireEvent.click(confirm); // REL-5: a double-click sends it once
    expect(await within(shown).findByText("Done.", { exact: false })).toBeInTheDocument();
    expect(within(shown).getByRole("link", { name: "Acme fleet" })).toHaveAttribute("href", "/deals/7");
    expect(changes(sent)).toEqual([
      { method: "POST", url: "/api/deals/7/move", body: { stage: "lost", before_id: null, after_id: 31 } },
    ]);
    expect(within(shown).queryByRole("button")).not.toBeInTheDocument();

    // R143: the pages showing that data refetch, and the copilot is told the result with the next question.
    expect(sent.filter((r) => r.method === "GET" && r.url === "/api/deals").length).toBeGreaterThan(1);
    await askAgain(panel, "What now?");
    expect(lastConversation(sent).slice(-2)).toEqual([
      { role: "change_result", status: "done", summary: MOVE.summary, error_code: null },
      { role: "user", content: "What now?" },
    ]);
  });

  it("R140 Cancel, or Escape on the card, changes nothing and says so", async () => {
    const { sent, panel } = proposing(MOVE);
    const shown = await card(panel);
    fireEvent.click(within(shown).getByRole("button", { name: "Cancel" }));
    expect(within(shown).getByText("Cancelled. Nothing was changed.")).toBeInTheDocument();
    expect(changes(sent)).toHaveLength(0);
    await askAgain(panel, "Fine");
    expect(lastConversation(sent).at(-2)).toEqual({
      role: "change_result",
      status: "cancelled",
      summary: MOVE.summary,
      error_code: null,
    });
  });

  it("R140 Escape on the card cancels it and leaves the panel open", async () => {
    const { sent, panel } = proposing(MOVE);
    const shown = await card(panel);
    fireEvent.keyDown(within(shown).getByRole("button", { name: "Confirm" }), { key: "Escape" });
    expect(within(shown).getByText("Cancelled. Nothing was changed.")).toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: "Copilot" })).toBeInTheDocument();
    expect(changes(sent)).toHaveLength(0);
  });

  it("R140 a new question cancels an open card", async () => {
    const { sent, panel } = proposing(MOVE);
    const shown = await card(panel);
    await askAgain(panel, "Which deals are late instead?");
    expect(within(shown).getByText("Cancelled. Nothing was changed.")).toBeInTheDocument();
    expect(changes(sent)).toHaveLength(0);
  });

  it("R142 a delete gives R30's message with the counts and the destructive Delete", async () => {
    const { sent, panel } = proposing(DELETE_ORG, { "DELETE /api/organizations/3": () => json(204) });
    const shown = await card(panel);
    expect(within(shown).getByText("Delete Acme Ltd?")).toBeInTheDocument();
    expect(
      within(shown).getByText("Its 4 contacts and 3 deals will be kept, with no organization. This can't be undone."),
    ).toBeInTheDocument();
    expect(within(shown).queryByRole("button", { name: "Confirm" })).not.toBeInTheDocument();
    const remove = within(shown).getByRole("button", { name: "Delete" });
    expect(remove).toHaveClass("btn-destructive");
    fireEvent.click(remove);
    expect(await within(shown).findByText("Done.")).toBeInTheDocument();
    expect(within(shown).queryByRole("link")).not.toBeInTheDocument(); // it's gone
    expect(changes(sent)).toEqual([{ method: "DELETE", url: "/api/organizations/3", body: undefined }]);
  });

  it("R143 R48 shows the API's error with the field messages, and tells the copilot it failed", async () => {
    const refused = {
      error: {
        code: "validation_failed",
        message: "Check the highlighted fields.",
        fields: { contact_id: "Choose a contact at this organization." },
        request_id: "abc",
      },
    };
    const { sent, panel } = proposing(MOVE, { "POST /api/deals/7/move": () => json(422, refused) });
    const shown = await card(panel);
    fireEvent.click(within(shown).getByRole("button", { name: "Confirm" }));
    expect(await within(shown).findByRole("alert")).toHaveTextContent(
      "Couldn't save the deal. Check the highlighted fields. Choose a contact at this organization.",
    );
    await askAgain(panel, "Why?");
    expect(lastConversation(sent).at(-2)).toEqual({
      role: "change_result",
      status: "failed",
      summary: MOVE.summary,
      error_code: "validation_failed",
    });
  });

  it("R144 a record that's gone shows R56's message", async () => {
    const gone = { error: { code: "not_found", message: "That record doesn't exist.", request_id: "abc" } };
    const { panel } = proposing(MOVE, { "POST /api/deals/7/move": () => json(404, gone) });
    const shown = await card(panel);
    fireEvent.click(within(shown).getByRole("button", { name: "Confirm" }));
    expect(await within(shown).findByRole("alert")).toHaveTextContent("This deal no longer exists");
  });

  it("SEC-21 refuses a request outside the allowed endpoints without sending it", async () => {
    const sneaky = { ...MOVE, request: { method: "DELETE", path: "/api/test/sign-in", body: null } };
    const { sent, panel } = proposing(sneaky);
    const shown = await card(panel);
    fireEvent.click(within(shown).getByRole("button", { name: "Confirm" }));
    expect(within(shown).getByRole("alert")).toHaveTextContent(NOT_ALLOWED);
    expect(changes(sent)).toHaveLength(0);
  });

  it("links a created record once done, and disables both buttons while sending", async () => {
    let finish: (r: Response) => void = () => {};
    const create = {
      kind: "create",
      summary: "Add the organization Gamma.",
      record: null,
      fields: [{ label: "Name", before: null, after: "Gamma" }],
      delete_impact: null,
      request: { method: "POST", path: "/api/organizations", body: { name: "Gamma" } },
    };
    const { sent, panel } = proposing(create, {
      "POST /api/organizations": () => new Promise<Response>((resolve) => (finish = resolve)),
    });
    const shown = await card(panel);
    expect(within(shown).getByText("None")).toBeInTheDocument(); // no value before a create
    fireEvent.click(within(shown).getByRole("button", { name: "Confirm" }));
    expect(within(shown).getByRole("button", { name: "Saving..." })).toBeDisabled();
    expect(within(shown).getByRole("button", { name: "Cancel" })).toBeDisabled();
    await waitFor(() => expect(sent.some((r) => r.url === "/api/organizations" && r.method === "POST")).toBe(true));
    await act(async () => finish(json(201, { id: 12, name: "Gamma" })));
    expect(await within(shown).findByRole("link", { name: "Gamma" })).toHaveAttribute("href", "/organizations/12");
  });

  it("R143 New conversation waits while a confirmed change is sending, so its result still shows and is told", async () => {
    let finish: (r: Response) => void = () => {};
    const { sent, panel } = proposing(MOVE, {
      "POST /api/deals/7/move": () => new Promise<Response>((resolve) => (finish = resolve)),
    });
    const shown = await card(panel);
    fireEvent.click(within(shown).getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(sent.some((r) => r.url === "/api/deals/7/move")).toBe(true));
    const fresh = within(panel).getByRole("button", { name: "New conversation" });
    expect(fresh).toBeDisabled();
    fireEvent.click(fresh);
    await act(async () => finish(json(200, { deal: {}, renumbered: [] })));
    expect(await within(shown).findByText("Done.", { exact: false })).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "New conversation" })).toBeEnabled();
    await askAgain(panel, "Next?");
    expect(lastConversation(sent).at(-2)).toEqual({
      role: "change_result",
      status: "done",
      summary: MOVE.summary,
      error_code: null,
    });
  });
});
