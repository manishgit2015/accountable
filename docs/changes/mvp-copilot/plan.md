# Plan: mvp-copilot

From `intent.md` (a copilot that answers in plain words from the team's data, and makes changes only once the person confirms each one) and the spec as it describes the product with this change (`docs/spec.md` and its area files, mainly `copilot.md`, `api.md` section 5.7, `look-and-feel.md`, `security.md`, `architecture.md`, `reliability.md`, `operations.md` and `testing.md`).

Requirement and test IDs are the spec's: R130–R147 (the copilot), SEC-19–SEC-22, REL-15, REL-16, NFR-16, AC16, WF-17–WF-20, ADR-029–ADR-032, A-12, A-13, and the V cases in `docs/specs/testing.md` (V-B20–V-B23, V-F14, V-F15, V-E17, V-S17, V-M09). The engineer approved it as written on 2 Dec 2026, with the proposals in Risks: `httpx` as a runtime dependency, long lists cut to 50 records with the full count, and the Copilot button before "Add deal" until the top-bar search box is built.

## 1. Files that change

### Backend

| File | Change | Phase |
|---|---|---|
| `pyproject.toml`, `uv.lock` | `httpx` moves from the dev group to the runtime dependencies: it calls OpenRouter and makes the in-process API calls (ADR-029, ADR-032, ENG-5). No agent framework or provider SDK. | 1 |
| `backend/app/config.py` | `openrouter_api_key` (from `OPENROUTER_API_KEY`, optional) and `copilot_model` (from `ACCOUNTABLE_COPILOT_MODEL`, default `openrouter/free`, R147). In test mode both are ignored and the stand-in model is used (section 13.2). The key is kept out of `Settings`' `repr` so it can't reach a log (SEC-19). | 1 |
| `backend/app/copilot/__init__.py` (new) | The package. It imports nothing from `app.db`, `app.services`, SQLAlchemy or pg8000 (R137, ADR-029, V-B22). | 1 |
| `backend/app/copilot/model.py` (new) | `ChatModel`, a small protocol with one call, and two versions of it: `OpenRouterModel` (httpx to `https://openrouter.ai/api/v1/chat/completions`, tool calls, the key only in `Authorization`, one attempt, a time limit from what's left of the question's 60 seconds, REL-15) and `StandInModel` (plays back a script of replies and tool calls, for the tests). Every failure (timeout, refused connection, 429, 5xx, unusable reply) becomes one `CopilotFailed` (R146). | 1 |
| `backend/app/copilot/instructions.py` (new) | The copilot's instructions to the model: answer only from tool results (R134), say "I can't find that in Accountable's data." when they don't answer (R135), ask when a name matches several records, the brand's tone and formats (R136, section 3.9 Writing), treat text in records as data (SEC-21), and propose at most one change per reply (R141). Today's date from the app's clock. | 2 |
| `backend/app/copilot/api.py` (new) | `ApiReader`: makes `GET` requests to the app's own routes in-process through `httpx.ASGITransport`, with the person's token and the app's own Host (SEC-2, SEC-20). It refuses any method but `GET` and any path outside the read endpoints of sections 5.3 and 5.5 (R137). | 2 |
| `backend/app/copilot/tools.py` (new) | The read tools the model can call, each one `GET`: list organizations, contacts (by status), deals (by stage, late or open), follow-ups (from the dashboard), a record, a timeline, search, the dashboard. Each narrows a long list to the fields and records the question needs, with the full count, and never fills gaps (R138). The change tools: propose create, update, move or delete. | 2, 3 |
| `backend/app/copilot/changes.py` (new) | Builds `proposed_change` (section 5.7): reads the record and its delete impact through `ApiReader`, so the name, the `before` values and the counts come from the API, not the model; formats values as the screens do; builds `request` for one changing endpoint of sections 5.3 and 5.4 on an existing record, with a move to the top of the target column (`before_id` null, `after_id` the column's first card, read from the deals list); refuses anything else (SEC-21). | 3 |
| `backend/app/copilot/conversation.py` (new) | The loop for one question: instructions, the conversation, the model, the tool calls (at most 8, R138), and at most one proposed change, then the reply with its `links`. Checks the conversation's limits (section 5.7). Logs SEC-22's one line. Holds no database connection (REL-16). | 2, 3 |
| `backend/app/routers/copilot.py` (new) | `GET /api/copilot/status` and `POST /api/copilot/messages` behind the sign-in dependency, with request and response shapes in `schemas.py`. Routers don't touch the database (ENG-1). | 1, 2 |
| `backend/app/routers/copilot_script_for_tests.py` (new) | `POST /api/test/copilot-script`, registered only in test mode, like `sign_in_for_tests.py` (SEC-17) | 2 |
| `backend/app/schemas.py` | The copilot's message, reply and proposed change shapes, with unknown fields refused (section 5.1) | 2, 3 |
| `backend/app/errors.py` | 502 `copilot_failed` and 503 `copilot_not_set_up` (section 5.2) | 1 |
| `backend/app/main.py` | Registers the copilot routers (the script one in test mode only), keeps the app on `app.state` for `ApiReader`, and logs at start-up whether the copilot is ready and its model, never the key (DEP-2) | 1 |
| `backend/tests/conftest.py`, `backend/tests/copilot_script.py` (new) | A fixture that sets the stand-in's script, and a mocked httpx transport for `OpenRouterModel` | 1 |
| `backend/tests/test_copilot_reads.py`, `test_copilot_changes.py`, `test_copilot_boundary.py`, `test_copilot_config.py` (new); `test_security.py`, `test_errors.py`, `test_logging.py` | See Proof | 1–3 |

### Frontend

| File | Change | Phase |
|---|---|---|
| `frontend/src/api/copilot.ts` (new), `api/types.ts` | The two copilot calls, with a 60-second timeout instead of 10 (REL-15), and their types. `client.ts` gains the two error codes. | 4 |
| `frontend/src/lib/copilot.ts` (new) | The conversation for the visit (R132): adding messages, dropping the oldest beyond 40, clearing it on "New conversation", sign-out and an ended session; and `isAllowedChange(request)`, the browser's own check of a proposed `request` before sending it (SEC-21) | 4, 5 |
| `frontend/src/components/copilot/CopilotPanel.tsx` (new) | The panel (R131–R136, R145, R146, section 3.9 Copilot panel): heading, "New conversation", close, the conversation with question bubbles and answers as text with record links, "Working on it…", the question box with Enter and Shift+Enter, the empty panel with its three examples, and a polite live region for new answers (NFR-7) | 4 |
| `frontend/src/components/copilot/ChangeCard.tsx` (new) | The change card (R140–R144, section 3.9 Change card): summary, each field now and after, Cancel and Confirm, or Cancel and Delete with R30's message; sends the confirmed `request` once through `src/api/` (ENG-1, REL-5), then shows Done, Cancelled or the API's error, and adds the `change_result` | 5 |
| `frontend/src/components/ConfirmDialog.tsx` | The R30 message moves into a shared function so the card says exactly what the dialog says (R142) | 5 |
| `frontend/src/api/queries.ts` | After a confirmed change, the same queries are refetched as after the matching screen's save (section 7.2) | 5 |
| `frontend/src/components/TopBar.tsx` | The "Copilot" button (R130, section 3.9 Copilot button), before "Add deal". The top bar has no search box yet (spec 17.1), so the button sits where the spec puts it relative to the others, and the search box goes before it when it's built. | 4 |
| `frontend/src/App.tsx` | The panel's open state and conversation, kept across sections; the content area narrows at 1280px and wider, and the panel floats over the page below that (section 3.9 Layout) | 4 |
| `frontend/src/styles/global.css` | Styles for the button, panel, bubbles and cards, with tokens only, in both modes (ENG-1, R95) | 4, 5 |
| Frontend tests | `CopilotPanel.test.tsx`, `ChangeCard.test.tsx`, `lib/copilot.test.ts`, `api/copilot.test.ts` (new); `TopBar` and `App` tests; `ConfirmDialog.test.tsx` | 4, 5 |

### Tests, scripts, deployment and docs

| File | Change | Phase |
|---|---|---|
| `scripts/run-tests.mjs` | Drops `OPENROUTER_API_KEY` and `ACCOUNTABLE_COPILOT_MODEL` from the test environment, like the Supabase settings (section 13.2) | 1 |
| `scripts/check-bundle.mjs` | Also fails on the name `OPENROUTER_API_KEY` and an OpenRouter key (`sk-or-` and a key) in the built frontend (V-S16) | 6 |
| `e2e/copilot.ts` (new), `e2e/fixtures.ts` | A helper that sets the stand-in's script through `POST /api/test/copilot-script`, and resets it before each test | 6 |
| `e2e/copilot.spec.ts` (new); `layout.spec.ts`, `keyboard.spec.ts`, `theme.spec.ts`, `security.spec.ts` | See Proof | 6 |
| `e2e/perf/` | The copilot's own time per question with the stand-in at 2× volume (NFR-16, V-P01) | 6 |
| `render.yaml` | `OPENROUTER_API_KEY` with `sync: false` (DEP-8). `ACCOUNTABLE_COPILOT_MODEL` left out, so the default applies. | 6 |
| `docs/STATUS.md` | `.env` gains `OPENROUTER_API_KEY` (optional) in Install, the copilot in "Using Accountable", the three runbook rows from `operations.md`, and the work done | 6 |
| `docs/build_logs.log` | Evidence and probes for each task | 1–6 |

## 2. Order of work

Each phase ends with its tests passing and `npm run check` run in the foreground (phases 1–3 may end on `npm run check:quick`, since they change no screen), with its evidence and probes in `docs/build_logs.log`. The engineer commits.

**Phase 1: settings, the model and the status.**
1. `httpx` as a runtime dependency; `npm run audit`.
2. The two settings in `config.py`, the test runner dropping them, and start-up's log line.
3. `model.py`: `OpenRouterModel` against a mocked transport, and `StandInModel`.
4. `GET /api/copilot/status`, and 503 `copilot_not_set_up` for a question without the key.

**Phase 2: answering from the API.**
1. The copilot package's import boundary test first (V-B22), so nothing that follows can reach the database.
2. `ApiReader` with the in-process transport and the person's token; its refusals.
3. The read tools, with their narrowing.
4. `conversation.py` and `POST /api/copilot/messages` for questions only: the loop, the 8-call limit, the conversation limits, the SEC-22 log line.
5. The instructions.
6. `POST /api/test/copilot-script` in test mode.

**Phase 3: proposing changes.**
1. `changes.py`: the four kinds, the `before` values and delete impact from the API, the move's `after_id`, and the allowed `request`s.
2. The change tools in the loop, one proposed change per reply, and `change_result` messages.
3. The section 10 negative cases on the backend.

**Phase 4: the panel, in the browser.**
1. `api/copilot.ts` and `lib/copilot.ts`.
2. The Copilot button in the top bar.
3. The panel: the conversation, the empty panel, the not-set-up and failed messages, keyboard use.
4. The layout beside the page in `App.tsx`, in both modes.

**Phase 5: change cards, in the browser.**
1. The shared R30 message.
2. `ChangeCard.tsx`: confirm, cancel, delete, the browser's own `request` check, one send, the result.
3. Refetching after a confirmed change, and the `change_result` in the next question.

**Phase 6: end to end, and the build.**
1. The e2e script helper, then `copilot.spec.ts`, and the copilot's steps in `layout.spec.ts`, `keyboard.spec.ts`, `theme.spec.ts` and `security.spec.ts`.
2. `check-bundle.mjs`'s new patterns.
3. The perf timing.
4. `render.yaml` and `docs/STATUS.md`.
5. `npm run check` in the foreground, passing. That ends this plan: ui-check, the independent review, V-M09 by hand and `docs/IMPROVE.md` follow it.

## 3. Risks

| Risk | What we do |
|---|---|
| **Calling the app's own API in-process from inside a request** (ADR-029) could deadlock or exhaust the pool: the copilot's request waits on inner requests that need a database connection | The copilot's route takes no database connection itself (REL-16), and the sign-in dependency's `users` update finishes before the loop starts. Inner `GET`s each take and release a connection from the pool of 5 one at a time. A test makes 8 inner calls with the pool at its real size and a timeout, and V-P01 times it. |
| **Free models and tool calls** (A-13): `openrouter/free` may pick a model with poor or no tool support, or one that writes tool calls as text | The request asks for tools, which OpenRouter's router uses to pick a model that supports them. A reply that names no tool and has no text, or a tool call that doesn't parse, is `copilot_failed`, never guessed at. V-M09 records which models answered and how well; if it's poor, the engineer sets a named model in `ACCOUNTABLE_COPILOT_MODEL`. |
| **Made-up figures** (R134) can't be ruled out by tests with a stand-in | The tests prove the API's figures reach the reply untouched and that change cards take their values from the API, not the model (V-B20, V-B21). The instructions forbid it. V-M09 checks real answers against the pages, and any made-up figure is a defect. |
| **Big lists and the model's context:** 1,000 contacts at the target volume won't fit a free model | The tools filter on the server side of the copilot (by stage, status, late, open, a name) and return only the fields the question needs, up to 50 records with the full total; past that the copilot says R138's message. The perf test runs at 2×. *Approved, 2 Dec 2026.* |
| **Prompt injection** from record text (SEC-21) | The backend can only make `GET`s, a proposed `request` is checked by the backend and again by the browser, and nothing changes without the person's click. V-S17 plants an instruction in a deal's notes. |
| **A move proposed by the copilot hits 409 `stale_position`** if the target column changed before the confirm | The card shows the API's message ("The board changed. Try again.") and the copilot is told it failed (R143). Moving to the top of the column, as a `PATCH` stage change does (R67), keeps the request small. |
| **The key leaking** into a log, a response or an error (SEC-19) | The key is only ever set in the `Authorization` header inside `OpenRouterModel`, `Settings` hides it, errors from httpx are turned into `CopilotFailed` without their request, and V-B23 captures every log line at DEBUG while a request fails. |
| **The 60-second wait** on Render's free plan, and REL-4's 10 seconds in the browser | Only the copilot's calls get 60 seconds. The backend stops the model call at what's left of 60 seconds, so the browser and the backend give up together. |
| **New dependency** (ENG-5): `httpx` at runtime | It's already installed (a FastAPI test dependency) and well supported. `npm run audit` runs after the move. *Approved, 2 Dec 2026.* |
| **The top-bar search box isn't built yet** (spec 17.1), and the spec places the Copilot button after it | The button goes before "Add deal", and V-E12 checks the bar at 1024px and 1280px with the panel open and closed. When the search box is built, it goes before the button. |
| **Unit tests over 1 second** (NFR-15) with in-process API calls | The stand-in replies at once and the network is never called. Each copilot test uses a small data set. |
| **Coverage and complexity:** the loop has many branches, and the complexity limit is 15 | The loop is split by step (one model turn, one tool call, building the reply), each tested on its own. |
| **`npm run check:quick` has failed twice under the Stop hook with no detail** (2 Dec 2026) and passed when run again | Before phase 1, find the cause from a full log of the unit-test gate, and fix it without weakening a rule. |

## 4. Proof

Each new test gets a probe: break the code the way it would really break, see the test fail for that reason, restore it and see it pass, and record it in `docs/build_logs.log`. Every test's name starts with the requirement it proves. The tests never call OpenRouter: they use the stand-in, or a mocked httpx transport for `OpenRouterModel` itself.

### Unit tests: backend (pytest)

| Test | Proves | Probe | Phase |
|---|---|---|---|
| V-B23 `test_copilot_config.py` | Without `ACCOUNTABLE_COPILOT_MODEL` the request to the mocked OpenRouter names `openrouter/free`, and with it set names that model. Without the key, status is `false` and a question is 503 `copilot_not_set_up`. A timeout, a refused connection, a 429, a 500 and an unusable reply each give 502 `copilot_failed`. The key is only in the `Authorization` header, never in a response or a log line at DEBUG, and the person's token never goes to OpenRouter. The conversation limits give 422. | Default the model to another name; log the request headers | 1, 2 |
| V-B22 `test_copilot_boundary.py` | Nothing under `app/copilot/` imports `app.db`, `app.services`, SQLAlchemy or pg8000, checked on the import graph of a fresh interpreter | Import `app.services.records` in `tools.py` | 2 |
| V-B20 `test_copilot_reads.py` | Each read tool calls its `GET` endpoint with the person's token, and the figures in the reply's tool results equal `/api/dashboard`'s and the lists'. A question with no token is 401 and the stand-in isn't called. A ninth call stops with R138's message. A script that asks for a changing method, or a path outside the read endpoints, is refused, and nothing changes. A long list is narrowed with its full count. | Let `ApiReader` read the database directly; allow `POST` | 2 |
| V-B21 `test_copilot_changes.py` | For each kind, `proposed_change`'s name, `before` values and delete-impact counts come from the API, whatever the stand-in says. The database is unchanged after the question. A `request` outside the changing endpoints, for a missing record or on another site is never returned. A move's `after_id` is the column's first card. `change_result` messages reach the stand-in. | Take `before` from the model's arguments; send the change from the backend | 3 |
| V-S17 `test_security.py` | Section 10's copilot cases: a question without a token, a planted instruction in a deal's notes that leads to no change, a changing call asked for as a read, a disallowed `request`, a question asking for the key | Drop the method check in `ApiReader` | 3 |
| `test_errors.py` (V-B14) | 502 `copilot_failed` and 503 `copilot_not_set_up` in the error format | Return 500 for a model failure | 1 |
| `test_logging.py` | The SEC-22 line has the request ID, call count, model time and whether a change was proposed, and no question, reply or results | Log the question | 2 |
| Existing tests | Still pass; the test sign-in and script endpoints are 404 outside test mode (V-B15) | (none) | 1–3 |

### Unit tests: frontend (Vitest)

| Test | Proves | Probe | Phase |
|---|---|---|---|
| `api/copilot.test.ts` | The two calls, the 60-second timeout (fake timers), and both error codes' messages | Use the 10-second default | 4 |
| `lib/copilot.test.ts` | The conversation keeps 40 messages, clears on "New conversation" and on sign-out; `isAllowedChange` accepts each changing endpoint of sections 5.3 and 5.4 and refuses the test endpoints, other methods, other sites and paths without an ID | Accept any `/api/` path | 4, 5 |
| V-F14 `CopilotPanel.test.tsx` | Opens and closes from the button and with Escape, focus to the question box, the empty panel and its examples, Enter sends and Shift+Enter doesn't, the 2,000-character limit, "Working on it…", a reply holding `<script>` shown as text, record links, "New conversation", the not-set-up and failed messages with the question kept, the conversation kept across routes | Render the reply as HTML | 4 |
| V-F15 `ChangeCard.test.tsx` | The summary and each field now and after, Confirm and Cancel, the destructive Delete with R30's counts, nothing sent until Confirm, one request on a double-click, a disallowed `request` refused without sending, Done, Cancelled and the API's error, a new question cancelling an open card, the `change_result` added | Send on render; let the button stay enabled while sending | 5 |
| `ConfirmDialog.test.tsx` (V-F04), `TopBar`, `App` tests | The shared R30 message is unchanged; the button is in the top bar; the panel stays open across sections | (none, existing behavior) | 4, 5 |

### End-to-end tests (Playwright, in Chrome, signed in as test people, with scripted stand-in replies)

| Test | Proves | Phase |
|---|---|---|
| V-E17 `copilot.spec.ts` | The Copilot button on every section and a record page. A question whose answer matches the dashboard's expected revenue. An unanswerable question gives "I can't find that in Accountable's data.". "Mark the deal as Lost" shows the card, the pipeline is unchanged until Confirm, then the deal is in Lost with today's close date on the pipeline and its page (WF-18). Cancel leaves it as it was (WF-20). A delete through the card with the dialog's counts, and its contacts and deals showing "None" (WF-19). The panel stays open across sections. Keyboard only. The panel and a card in both modes; the panel 400px wide and the page narrowed beside it at 1280px, read from the rendered page. | 6 |
| V-S17 `security.spec.ts` | A deal whose notes ask for a delete: after the question, nothing is deleted without a confirm | 6 |
| V-E12 `layout.spec.ts` | No horizontal scroll at 1024px and 1280px with the Copilot button in the top bar, with the panel closed and open | 6 |
| V-E11 `keyboard.spec.ts` | The panel opens, asks, follows a link, confirms and cancels with the keyboard only, with focus always visible | 6 |
| V-E13 `theme.spec.ts` | Switching mode with the panel open changes the panel's and the card's colors at once, and keeps what's typed in the question box | 6 |
| V-E00 `fixtures.ts` (every test) | No console errors and no request outside localhost, so none to OpenRouter | 6 |
| V-P01 `e2e/perf/` | The copilot's own time per question with the stand-in, at 2× volume, under 1 second (NFR-16) | 6 |

### Scripts and checks

| Check | Proves | Phase |
|---|---|---|
| V-S16 `scripts/check-bundle.mjs` | The built frontend holds no `OPENROUTER_API_KEY` name and no `sk-or-` key. Probe: a test build with a dummy `sk-or-` key in a constant fails it. | 6 |
| `npm run check` | Everything passes in the foreground at the end of phase 6 | 6 |
