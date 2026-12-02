// The copilot's calls (spec 5.7): the 60-second timeout instead of 10 (REL-15), and the panel's messages
// for each failure (R145, R146).
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, REQUEST_TIMEOUT_MS } from "./client";
import { askCopilot, COPILOT_MESSAGES, COPILOT_TIMEOUT_MS, copilotErrorMessage, getCopilotStatus } from "./copilot";
import { fakeApi, json } from "../test/app";

afterEach(() => vi.unstubAllGlobals());

function hangingFetch() {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      (_url: string, init: RequestInit) =>
        new Promise((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
        }),
    ),
  );
}

describe("the copilot's API calls", () => {
  it("reads the status and sends the conversation in the API's own names", async () => {
    const sent = fakeApi({
      "GET /api/copilot/status": { ready: true },
      "POST /api/copilot/messages": { reply: "Hi.", links: [], proposed_change: null },
    });
    await expect(getCopilotStatus()).resolves.toEqual({ ready: true });
    const reply = await askCopilot([
      { role: "change_result", status: "done", summary: "Move it.", errorCode: null },
      { role: "user", content: "Next?" },
    ]);
    expect(reply).toEqual({ reply: "Hi.", links: [], proposedChange: null });
    expect(sent[1]?.body).toEqual({
      messages: [
        { role: "change_result", status: "done", summary: "Move it.", error_code: null },
        { role: "user", content: "Next?" },
      ],
    });
  });

  it("REL-15 waits 60 seconds for an answer, not 10", async () => {
    vi.useFakeTimers();
    hangingFetch();
    const pending = askCopilot([{ role: "user", content: "Slow?" }]).catch((e: unknown) => e);
    let settled = false;
    void pending.then(() => (settled = true));
    await vi.advanceTimersByTimeAsync(REQUEST_TIMEOUT_MS + 1);
    expect(settled).toBe(false);
    await vi.advanceTimersByTimeAsync(COPILOT_TIMEOUT_MS - REQUEST_TIMEOUT_MS);
    const error = (await pending) as ApiError;
    expect(error.code).toBe("timeout");
    expect(COPILOT_TIMEOUT_MS).toBe(60_000);
  });

  it("R145 R146 gives the panel's message for each failure, with the reference", async () => {
    fakeApi({
      "POST /api/copilot/messages": () =>
        json(502, { error: { code: "copilot_failed", message: "x", request_id: "9f2c1a7b00000000" } }),
    });
    const failed = await askCopilot([{ role: "user", content: "Hi" }]).catch((e: unknown) => e);
    expect(copilotErrorMessage(failed)).toBe(`${COPILOT_MESSAGES.failed} Reference: 9f2c1a7b`);
    const notSetUp = new ApiError({ status: 503, code: "copilot_not_set_up", message: "x" });
    expect(copilotErrorMessage(notSetUp)).toBe(
      "The copilot isn't set up. Ask whoever runs Accountable to add the OpenRouter key.",
    );
    expect(copilotErrorMessage(new ApiError({ status: 0, code: "timeout", message: "x" }))).toBe(
      "The copilot couldn't answer just now. Try again in a minute.",
    );
    expect(copilotErrorMessage(new Error("boom"))).toBe(COPILOT_MESSAGES.failed);
  });
});
