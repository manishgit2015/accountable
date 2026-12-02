// V-F14: the copilot panel (R130–R133, R136, R145, R146): opening and closing, the empty panel, asking,
// answers as text with record links, New conversation, the failure messages, and the conversation kept across pages.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App } from "../../App";
import { fakeApi, json, renderPage, type FakeRoute } from "../../test/app";
import { EMPTY_LINE, EXAMPLES, QUESTION_LABEL } from "./CopilotPanel";

afterEach(() => vi.unstubAllGlobals());

const READY = { "GET /api/copilot/status": { ready: true } };

function answer(reply: string, extra: Record<string, unknown> = {}) {
  return { reply, links: [], proposed_change: null, ...extra };
}

function openApp(routes: Record<string, FakeRoute> = {}, at = "/deals") {
  const sent = fakeApi({ ...READY, ...routes });
  const view = renderPage(<App />, { at });
  fireEvent.click(screen.getByRole("button", { name: "Copilot" }));
  const panel = screen.getByRole("complementary", { name: "Copilot" });
  return { sent, panel, view };
}

function questions(sent: ReturnType<typeof fakeApi>) {
  return sent.filter((r) => r.url === "/api/copilot/messages");
}

describe("the Copilot button and panel (R130, R131)", () => {
  it("opens from the top bar with focus in the question box, and closes from the button, X and Escape", async () => {
    fakeApi(READY);
    renderPage(<App />, { at: "/deals" });
    const button = screen.getByRole("button", { name: "Copilot" });
    expect(button).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(button);
    expect(button).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("textbox", { name: QUESTION_LABEL })).toHaveFocus();
    fireEvent.click(button);
    expect(screen.queryByRole("complementary", { name: "Copilot" })).not.toBeInTheDocument();

    fireEvent.click(button);
    fireEvent.click(screen.getByRole("button", { name: "Close copilot" }));
    expect(screen.queryByRole("complementary", { name: "Copilot" })).not.toBeInTheDocument();

    fireEvent.click(button);
    fireEvent.keyDown(screen.getByRole("textbox", { name: QUESTION_LABEL }), { key: "Escape" });
    expect(screen.queryByRole("complementary", { name: "Copilot" })).not.toBeInTheDocument();
    await waitFor(() => expect(button).toHaveFocus());
  });

  it("R133 shows the empty panel with three examples, and an example asks itself", async () => {
    const { sent, panel } = openApp({ "POST /api/copilot/messages": answer("Two deals close this month.") });
    expect(within(panel).getByText(EMPTY_LINE)).toBeInTheDocument();
    const examples = EXAMPLES.map((text) => within(panel).getByRole("button", { name: text }));
    expect(examples).toHaveLength(3);
    fireEvent.click(examples[1] as HTMLElement);
    expect(await within(panel).findByText("Two deals close this month.")).toBeInTheDocument();
    expect(questions(sent)[0]?.body).toEqual({
      messages: [{ role: "user", content: "Which follow-ups are overdue?" }],
    });
    expect(within(panel).queryByText(EMPTY_LINE)).not.toBeInTheDocument();
  });
});

describe("asking (R132, R136)", () => {
  it("Enter sends, Shift+Enter doesn't, and Working on it… shows until the answer comes", async () => {
    let finish: (r: Response) => void = () => {};
    const { sent, panel } = openApp({
      "POST /api/copilot/messages": () => new Promise<Response>((resolve) => (finish = resolve)),
    });
    const box = within(panel).getByRole("textbox", { name: QUESTION_LABEL });
    fireEvent.change(box, { target: { value: "Which deals are late?" } });
    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    expect(questions(sent)).toHaveLength(0);
    fireEvent.keyDown(box, { key: "Enter" });
    expect(within(panel).getByText("Which deals are late?")).toHaveClass("copilot-question");
    expect(await within(panel).findByText("Working on it…")).toBeInTheDocument();
    expect(box).toBeDisabled();
    expect(box).toHaveValue("");
    await act(async () => finish(json(200, answer("One: Acme pilot."))));
    expect(await within(panel).findByText("One: Acme pilot.")).toBeInTheDocument();
    expect(within(panel).queryByText("Working on it…")).not.toBeInTheDocument();
    expect(box).toBeEnabled();
    expect(questions(sent)).toHaveLength(1);
  });

  it("keeps a question to 2,000 characters and sends nothing blank", () => {
    const { sent, panel } = openApp();
    const box = within(panel).getByRole("textbox", { name: QUESTION_LABEL });
    expect(box).toHaveAttribute("maxLength", "2000");
    fireEvent.change(box, { target: { value: "   " } });
    expect(within(panel).getByRole("button", { name: "Ask" })).toBeDisabled();
    fireEvent.keyDown(box, { key: "Enter" });
    expect(questions(sent)).toHaveLength(0);
  });

  it("SEC-6 shows an answer holding a script as text, and the records it names as links", async () => {
    const reply = "Acme fleet is at <script>alert(1)</script> risk.";
    const links = [{ kind: "deal", id: 7, name: "Acme fleet" }];
    const { panel } = openApp({ "POST /api/copilot/messages": answer(reply, { links }) });
    fireEvent.change(within(panel).getByRole("textbox"), { target: { value: "Risky deals?" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(within(panel).queryByText("Working on it…")).not.toBeInTheDocument());
    expect(panel.querySelector("script")).toBeNull();
    const link = within(panel).getByRole("link", { name: "Acme fleet" });
    expect(link).toHaveAttribute("href", "/deals/7");
    expect(link.closest("p")?.textContent).toBe(reply);
  });

  it("R132 New conversation clears it, and the next question starts afresh", async () => {
    const { sent, panel } = openApp({ "POST /api/copilot/messages": answer("Four.") });
    fireEvent.change(within(panel).getByRole("textbox"), { target: { value: "How many?" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Ask" }));
    await within(panel).findByText("Four.");
    fireEvent.click(within(panel).getByRole("button", { name: "New conversation" }));
    expect(within(panel).queryByText("Four.")).not.toBeInTheDocument();
    expect(within(panel).getByText(EMPTY_LINE)).toBeInTheDocument();
    fireEvent.change(within(panel).getByRole("textbox"), { target: { value: "Again?" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Ask" }));
    await within(panel).findByText("Four.");
    expect(questions(sent)[1]?.body).toEqual({ messages: [{ role: "user", content: "Again?" }] });
  });

  it("R131 R132 keeps the conversation open across sections and when closed and reopened", async () => {
    const { panel } = openApp({ "POST /api/copilot/messages": answer("Four deals.") });
    fireEvent.change(within(panel).getByRole("textbox"), { target: { value: "How many?" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Ask" }));
    await within(panel).findByText("Four deals.");
    fireEvent.click(screen.getByRole("link", { name: "Pipeline" }));
    expect(await screen.findByRole("heading", { name: "Pipeline" })).toBeInTheDocument();
    expect(within(screen.getByRole("complementary", { name: "Copilot" })).getByText("Four deals.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Copilot" }));
    fireEvent.click(screen.getByRole("button", { name: "Copilot" }));
    expect(screen.getByText("How many?")).toBeInTheDocument();
  });
});

describe("when it can't answer (R145, R146)", () => {
  it("R145 says it isn't set up, with the question box disabled", async () => {
    fakeApi({ "GET /api/copilot/status": { ready: false } });
    renderPage(<App />, { at: "/deals" });
    fireEvent.click(screen.getByRole("button", { name: "Copilot" }));
    expect(
      await screen.findByText("The copilot isn't set up. Ask whoever runs Accountable to add the OpenRouter key."),
    ).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: QUESTION_LABEL })).toBeDisabled();
  });

  it("R146 says it couldn't answer, with the reference, and keeps the question in the box", async () => {
    const failed = { error: { code: "copilot_failed", message: "x", request_id: "9f2c1a7b0000" } };
    const { panel } = openApp({ "POST /api/copilot/messages": () => json(502, failed) });
    const box = within(panel).getByRole("textbox", { name: QUESTION_LABEL });
    fireEvent.change(box, { target: { value: "Which deals are late?" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Ask" }));
    expect(await within(panel).findByRole("alert")).toHaveTextContent(
      "The copilot couldn't answer just now. Try again in a minute. Reference: 9f2c1a7b",
    );
    expect(box).toHaveValue("Which deals are late?");
    expect(within(panel).queryByText("Which deals are late?", { selector: "p" })).not.toBeInTheDocument();
  });

  it("R145 a question answered 503 copilot_not_set_up shows the not-set-up message", async () => {
    const notSetUp = { error: { code: "copilot_not_set_up", message: "x", request_id: null } };
    const { panel } = openApp({ "POST /api/copilot/messages": () => json(503, notSetUp) });
    fireEvent.change(within(panel).getByRole("textbox"), { target: { value: "Hi" } });
    fireEvent.click(within(panel).getByRole("button", { name: "Ask" }));
    expect(
      await within(panel).findByText(
        "The copilot isn't set up. Ask whoever runs Accountable to add the OpenRouter key.",
      ),
    ).toBeInTheDocument();
  });
});
