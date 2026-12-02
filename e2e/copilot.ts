// The copilot's stand-in model in the end-to-end tests (section 13.2): each test scripts what the "model" asks
// for and says, through POST /api/test/copilot-script, which exists only in test mode (SEC-17). The tests never
// reach OpenRouter, and fixtures.ts resets the script before every test.
import type { APIRequestContext, Page } from "@playwright/test";

export type Step = { say: string } | { call: string; arguments?: Record<string, unknown> } | { fail: true };

export const say = (text: string): Step => ({ say: text });
export const call = (tool: string, args: Record<string, unknown> = {}): Step => ({ call: tool, arguments: args });

/** Set the stand-in's script for the next questions. `base` is the app's own address (the Origin check, SEC-3). */
export async function setScript(request: APIRequestContext, base: string, steps: Step[]): Promise<void> {
  const origin = new URL(base).origin;
  const response = await request.post(`${origin}/api/test/copilot-script`, {
    data: { steps },
    headers: { Origin: origin },
  });
  if (response.status() !== 204) throw new Error(`Setting the copilot script failed: ${response.status()}`);
}

/** Open the copilot from the top bar and return the panel. */
export async function openCopilot(page: Page) {
  await page.locator(".topbar").getByRole("button", { name: "Copilot" }).click();
  return page.getByRole("complementary", { name: "Copilot" });
}

/** Ask a question in the panel, as a person types it and presses Enter. */
export async function ask(page: Page, question: string): Promise<void> {
  const box = page.getByRole("textbox", { name: "Ask about your organizations, contacts and deals" });
  await box.fill(question);
  await box.press("Enter");
}
