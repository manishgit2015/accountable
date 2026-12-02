# Intent: copilot

## Problem

Finding an answer in Accountable means knowing which page, table or chart holds it, and some questions ("which deals in Negotiation haven't had an activity this month?") need several pages and some arithmetic. Small changes, such as marking a deal Lost, mean finding the record first. People would rather ask in plain words.

## Proposed outcome

A copilot, opened as a panel from the top bar beside any page in Accountable, that answers questions about the team's data in natural language, from the organizations, contacts, deals and activities the app already holds, and makes changes to that data when asked.

## Constraints

- The copilot reads and changes data only through Accountable's own API (spec section 5), as the signed-in person, never through the database directly. A change through the copilot follows the same rules and validation as the same change on the screens (for example R15–R18 when a deal's stage changes, and R31–R33 for a delete), and records the signed-in person as who changed it (section 3.12).
- Before any change, it shows what it's about to do and waits for the person to confirm. Nothing changes until they do, and declining changes nothing. Each change is confirmed on its own.
- It never makes up data or numbers. Every fact and figure in an answer comes from what the API returned. When it can't find the answer, or isn't sure, it says it doesn't know.
- The model comes from OpenRouter, with the key in `.env` as `OPENROUTER_API_KEY`. The key is a secret: it stays on the server and never reaches the browser, the logs or the repository (as `DATABASE_URL` does, SEC-9).
- The model is a server setting in `.env` (and Render's settings), next to the key, with one model for the whole team. Its default is `openrouter/free`, OpenRouter's router across its free models. The plan names the setting.
- The tests run offline, as they do today (section 13.2): they never call OpenRouter, and use a stand-in for the model.
- The copilot follows the brand, in light and dark mode.

## Decisions

Answers from the product owner, 2 Dec 2026:

- The copilot can read and make changes, but before any change it shows what it's about to do and waits for the person to confirm. (This replaces the earlier answer the same day that it would be read-only.)
- The change's branch is `mvp-copilot`, and this folder is named after it, as AGENTS.md requires (the notes asked for `docs/changes/copilot/`).
- The model is set in `.env`, for the whole team, not chosen in the app.
- The copilot opens as a panel from the top bar, beside any page.
- The copilot can delete records too, confirmed like any other change. Before a delete it shows what else the delete affects, as the screens do (R31–R33).
- Sending the records the copilot looks up to OpenRouter and its free models' providers is accepted, knowing some free providers may log prompts or train on them (spec A-12).

## Not in this change

- Changes made without the person's confirmation, or several changes confirmed at once.
- Choosing the model in the app, or a model per person.
- Other model providers than OpenRouter.
- Data from outside Accountable (the web, email, documents).
- Voice input.

## Success criteria

1. `npm run check` passes.
2. Asked a question whose answer is in the data, the copilot answers with the same figures the app's own pages show (proved by tests with a stand-in model that check the copilot uses the API's figures).
3. Asked a question the data can't answer, the copilot says it doesn't know, and gives no made-up figures.
4. The copilot reaches data only through the API: a test proves it has no database access of its own.
5. Asked to make a change ("mark the Acme deal as Lost"), the copilot shows what it will do and changes nothing until the person confirms. Once confirmed, the change is made through the API with the same effect as on the screens (the deal is Lost, with today's close date). Declined, nothing changes.
6. Asked to delete a record, the copilot shows what the delete affects, as the screens' delete dialog does, and deletes nothing until the person confirms.
7. The copilot panel opens from the top bar on every page.
8. `OPENROUTER_API_KEY` never appears in a response, a log line or the built frontend.
9. Without a model setting, the copilot uses `openrouter/free`.
