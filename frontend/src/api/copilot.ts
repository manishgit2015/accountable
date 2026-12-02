// The copilot's two calls (spec 5.7). A question gets 60 seconds instead of REL-4's 10 (REL-15). The backend
// gives up at 55, so a slow model ends in its 502 with a reference (R146), not in the browser's own timeout.
import { ApiError, apiRequest } from "./client";
import type { CopilotApiMessage, CopilotReply, CopilotStatus } from "./types";

export const COPILOT_TIMEOUT_MS = 60_000;

export const COPILOT_MESSAGES = {
  failed: "The copilot couldn't answer just now. Try again in a minute.",
  notSetUp: "The copilot isn't set up. Ask whoever runs Accountable to add the OpenRouter key.",
} as const;

export function getCopilotStatus(signal?: AbortSignal): Promise<CopilotStatus> {
  return apiRequest<CopilotStatus>("GET", "/api/copilot/status", { signal });
}

export function askCopilot(messages: CopilotApiMessage[], signal?: AbortSignal): Promise<CopilotReply> {
  return apiRequest<CopilotReply>("POST", "/api/copilot/messages", {
    body: { messages },
    signal,
    timeoutMs: COPILOT_TIMEOUT_MS,
  });
}

/**
 * What the panel says when a question fails (R145, R146), with the reference when there is one (OBS-3).
 * A browser timeout or a lost connection is the same "couldn't answer" to the person.
 */
export function copilotErrorMessage(error: unknown): string {
  if (error instanceof ApiError && error.code === "copilot_not_set_up") return COPILOT_MESSAGES.notSetUp;
  const reference = error instanceof ApiError ? error.reference : null;
  return reference ? `${COPILOT_MESSAGES.failed} ${reference}` : COPILOT_MESSAGES.failed;
}
