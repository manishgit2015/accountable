// V-E17: the copilot in real Chrome, with scripted stand-in replies (AC16, R130–R144, WF-17–WF-20).
// The stand-in plays the model; everything else is the real app: the API calls it makes, the change cards,
// the confirmed request the browser sends, and the pages that show the result.
import type { APIRequestContext, Page } from "@playwright/test";

import { ask, call, openCopilot, say, setScript } from "./copilot";
import { expect, test } from "./fixtures";

interface Deal {
  id: number;
  name: string;
  stage: string;
  organizationName: string | null;
}

async function json<T>(request: APIRequestContext, path: string): Promise<T> {
  const response = await request.get(path);
  expect(response.ok(), path).toBe(true);
  return (await response.json()) as T;
}

/** A sample deal in Negotiation, to mark as Lost. */
async function negotiationDeal(request: APIRequestContext): Promise<Deal> {
  const deals = await json<{ id: number; name: string; stage: string; organization_name: string | null }[]>(
    request,
    "/api/deals",
  );
  const deal = deals.find((d) => d.stage === "negotiation");
  if (!deal) throw new Error("The sample data has no deal in Negotiation");
  return { id: deal.id, name: deal.name, stage: deal.stage, organizationName: deal.organization_name };
}

function card(page: Page) {
  return page.getByRole("region", { name: /^Change:/ });
}

function column(page: Page, stage: string) {
  return page.getByRole("region", { name: `${stage} column` });
}

const money = (n: number) => `$${n.toLocaleString("en-US")}`;

/** The dashboard's short form ($1.2M, $82.5K), as frontend/src/lib/format.ts writes it. */
function shortMoney(n: number): string {
  if (n >= 1e6) return `$${(n / 1e6).toFixed(2).replace(/\.?0+$/, "")}M`;
  if (n >= 1e3) return `$${(n / 1e3).toFixed(n >= 1e5 ? 0 : 1).replace(/\.0$/, "")}K`;
  return `$${n}`;
}

test("R130 the Copilot button is in the top bar on every section and a record page", async ({ page }) => {
  for (const path of ["/", "/pipeline", "/deals", "/contacts", "/organizations", "/deals/1"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const button = page.locator(".topbar").getByRole("button", { name: "Copilot" });
    await expect(button, path).toBeVisible();
    await expect(button).toHaveAttribute("aria-pressed", "false");
  }
  const panel = await openCopilot(page);
  await expect(panel).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Ask about your organizations, contacts and deals" })).toBeFocused();
});

test("WF-17 AC16 an answer gives the same expected revenue as the dashboard", async ({ page, request, baseURL }) => {
  const board = await json<{ summary: { expected_revenue: number } }>(request, "/api/dashboard");
  const expected = board.summary.expected_revenue;
  await setScript(request, baseURL ?? "", [
    call("get_dashboard"),
    say("The open pipeline is expected to bring in {{summary.expected_revenue|money}}."),
  ]);
  await page.goto("/");
  const figure = await page.getByTestId("figure-expected").textContent();
  const panel = await openCopilot(page);
  await ask(page, "What's expected from the open pipeline?");
  await expect(panel.getByText(`The open pipeline is expected to bring in ${money(expected)}.`)).toBeVisible();
  // The dashboard shows the same figure, in its short form ($1.2M, $82.5K).
  expect(figure).toContain(shortMoney(expected));
  // The page is still usable beside the panel (R131).
  await page.locator("nav").getByRole("link", { name: "Deals" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Deals" })).toBeVisible();
  await expect(panel.getByText(`${money(expected)}.`, { exact: false })).toBeVisible();
});

test("R135 a question the data can't answer gets I can't find that", async ({ page, request, baseURL }) => {
  await setScript(request, baseURL ?? "", [say("I can't find that in Accountable's data.")]);
  await page.goto("/");
  const panel = await openCopilot(page);
  await ask(page, "What's Acme's share price?");
  await expect(panel.getByText("I can't find that in Accountable's data.")).toBeVisible();
  await expect(card(page)).toHaveCount(0);
});

test("WF-18 R16 marking a deal Lost changes nothing until Confirm, then it's Lost with today's close date", async ({
  page,
  request,
  baseURL,
}) => {
  const deal = await negotiationDeal(request);
  await setScript(request, baseURL ?? "", [
    call("list_deals", { stage: "negotiation" }),
    call("propose_move", { deal_id: deal.id, stage: "lost" }),
    say(`I can move ${deal.name} to Lost once you confirm.`),
  ]);
  await page.goto("/pipeline");
  const panel = await openCopilot(page);
  await ask(page, `Mark the ${deal.name} deal as Lost`);
  const shown = card(page);
  await expect(shown.getByText(`Move ${deal.name} from Negotiation to Lost.`)).toBeVisible();
  await expect(shown.getByRole("definition").filter({ hasText: "21 Nov 2026" })).toBeVisible();

  // Nothing has changed yet: the card is still in Negotiation, on the page and in the API.
  await expect(column(page, "Negotiation").getByText(deal.name, { exact: true })).toBeVisible();
  expect((await json<{ stage: string }>(request, `/api/deals/${deal.id}`)).stage).toBe("negotiation");

  await shown.getByRole("button", { name: "Confirm" }).click();
  await expect(shown.getByText("Done.")).toBeVisible();
  await expect(column(page, "Lost").getByText(deal.name, { exact: true })).toBeVisible();
  await expect(column(page, "Negotiation").getByText(deal.name, { exact: true })).toHaveCount(0);

  await shown.getByRole("link", { name: deal.name }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(deal.name);
  const main = page.getByRole("main");
  await expect(main.getByLabel("Stage", { exact: true })).toHaveValue("lost");
  await expect(main.getByText("Close date", { exact: true }).locator("xpath=following-sibling::dd[1]")).toHaveText(
    "21 Nov 2026",
  );
  await expect(panel).toBeVisible(); // R131: still open on the record page
});

test("WF-20 Cancel leaves the deal as it was", async ({ page, request, baseURL }) => {
  const deal = await negotiationDeal(request);
  await setScript(request, baseURL ?? "", [call("propose_move", { deal_id: deal.id, stage: "lost" }), say("Ready.")]);
  await page.goto("/pipeline");
  await openCopilot(page);
  await ask(page, `Mark the ${deal.name} deal as Lost`);
  await card(page).getByRole("button", { name: "Cancel" }).click();
  await expect(card(page).getByText("Cancelled. Nothing was changed.")).toBeVisible();
  await expect(column(page, "Negotiation").getByText(deal.name, { exact: true })).toBeVisible();
  expect((await json<{ stage: string }>(request, `/api/deals/${deal.id}`)).stage).toBe("negotiation");
});

test("WF-19 R142 a delete through the card gives the dialog's counts, and its records show None", async ({
  page,
  request,
  baseURL,
}) => {
  const orgs = await json<{ id: number; name: string; contact_count: number }[]>(request, "/api/organizations");
  const org = orgs.find((o) => o.contact_count > 0);
  if (!org) throw new Error("The sample data has no organization with contacts");
  const impact = await json<{ contacts_kept: number; deals_kept: number }>(
    request,
    `/api/organizations/${org.id}/delete-impact`,
  );
  const contacts = await json<{ id: number; organization_id: number | null }[]>(request, "/api/contacts");
  const contact = contacts.find((c) => c.organization_id === org.id);
  await setScript(request, baseURL ?? "", [
    call("propose_delete", { kind: "organization", id: org.id }),
    say(`Deleting ${org.name} is ready to confirm.`),
  ]);
  await page.goto("/organizations");
  await openCopilot(page);
  await ask(page, `Delete the organization ${org.name}`);
  const shown = card(page);
  await expect(shown.getByText(`Delete ${org.name}?`)).toBeVisible();
  const plural = (n: number, one: string) => `${n} ${n === 1 ? one : `${one}s`}`;
  await expect(
    shown.getByText(
      `Its ${plural(impact.contacts_kept, "contact")} and ${plural(impact.deals_kept, "deal")} will be kept, with no organization. This can't be undone.`,
    ),
  ).toBeVisible();
  expect((await request.get(`/api/organizations/${org.id}`)).status()).toBe(200);

  await shown.getByRole("button", { name: "Delete" }).click();
  await expect(shown.getByText("Done.")).toBeVisible();
  expect((await request.get(`/api/organizations/${org.id}`)).status()).toBe(404);
  await page.goto(`/contacts/${contact?.id}`);
  await expect(page.getByText("Organization").locator("xpath=following-sibling::dd[1]")).toHaveText("None");
});

test("R131 R132 the panel and its conversation stay open across sections", async ({ page, request, baseURL }) => {
  await setScript(request, baseURL ?? "", [say("There are 45 deals.")]);
  await page.goto("/");
  const panel = await openCopilot(page);
  await ask(page, "How many deals are there?");
  await expect(panel.getByText("There are 45 deals.")).toBeVisible();
  for (const name of ["Pipeline", "Deals", "Contacts", "Organizations", "Dashboard"]) {
    await page.locator("nav").getByRole("link", { name }).click();
    await expect(panel.getByText("There are 45 deals.")).toBeVisible();
    await expect(panel.getByText("How many deals are there?")).toBeVisible();
  }
});

for (const mode of ["light", "dark"] as const) {
  test(`R131 R95 the panel is 400px wide beside the narrowed page at 1280px, with a card, in ${mode} mode`, async ({
    page,
    request,
    baseURL,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.emulateMedia({ colorScheme: mode });
    await page.addInitScript(() => window.localStorage.setItem("accountable.theme", "system"));
    const deal = await negotiationDeal(request);
    await setScript(request, baseURL ?? "", [call("propose_move", { deal_id: deal.id, stage: "won" }), say("Ready.")]);
    await page.goto("/deals");
    const main = page.getByRole("main");
    const before = await main.boundingBox();
    const panel = await openCopilot(page);
    await ask(page, "Mark it Won");
    await expect(card(page)).toBeVisible();

    const box = await panel.boundingBox();
    const after = await main.boundingBox();
    expect(box?.width).toBe(400);
    expect(Math.round((box?.x ?? 0) + (box?.width ?? 0))).toBe(1280 - 16);
    expect((after?.x ?? 0) + (after?.width ?? 0)).toBeLessThanOrEqual(box?.x ?? 0);
    expect(after?.width).toBeLessThan(before?.width ?? 0);

    const colors =
      mode === "light"
        ? { panel: "rgb(255, 255, 255)", raised: "rgb(255, 255, 255)", bubble: "rgb(7, 59, 76)" }
        : { panel: "rgb(0, 0, 0)", raised: "rgb(14, 50, 64)", bubble: "rgb(7, 59, 76)" };
    const bg = (l: ReturnType<Page["locator"]>) => l.evaluate((e) => getComputedStyle(e).backgroundColor);
    expect(await bg(panel)).toBe(colors.panel);
    expect(await bg(card(page))).toBe(colors.raised);
    expect(await bg(panel.locator(".copilot-question"))).toBe(colors.bubble);
    await page.screenshot({ path: `test-results/copilot/panel-${mode}.png` });
  });
}
