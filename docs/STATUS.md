The MVP is released as `v0.1.0` (22 Nov 2026), built from `docs/changes/mvp/plan.md`, phases 0 to 5. `docs/spec.md` summarizes the whole product and indexes its area files in `docs/specs/`, which hold the detail, and each change has its own folder in `docs/changes/`. A few verification runs are still open (see "Next").

## Using Accountable

Accountable is a CRM a small team shares. Everyone signs in with an email and password, and everyone works on the same data, which lives in Postgres on Supabase. It needs the internet, for Supabase. (Change `mvp-multiuser`; the tests still run offline.)

### Install (once)

1. **Node.js 24 or later.** Install the current LTS from https://nodejs.org. Check with `node --version`.
2. **uv** (it runs the Python backend and downloads Python 3.12 for you). Follow https://docs.astral.sh/uv/getting-started/installation/: on Windows `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`, on macOS and Linux `curl -LsSf https://astral.sh/uv/install.sh | sh`. Open a new terminal afterwards. Check with `uv --version`.
3. **Google Chrome**, only if you run the tests.
4. Get the code: `git clone <repository>` and `cd accountable`.
5. **`.env`** at the top of the repository (git ignores it), with three settings from the team's Supabase project:
   - `DATABASE_URL`: the session pooler address, with the database password (dashboard: Connect, Session pooler). The password is the one secret (SEC-9).
   - `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` (dashboard: Project Settings, API). The key is meant for browsers and isn't secret.

The first `npm run dev` installs the rest itself (the npm packages, the Python packages and Python 3.12), then checks the three settings and names any that's missing.

### Run

- `npm run dev`, then open **http://127.0.0.1:5173** and sign in. It uses the team's data on Supabase: there's no local copy to fall back to (ADR-027). The first start on an empty database creates the tables and loads the sample data.
- `npm run build`, then `npm run start`, runs it the way Render does: one process serving the built page and the API at **http://127.0.0.1:8000** (DEP-9).
- On Windows, if PowerShell says "running scripts is disabled", type `npm.cmd` instead of `npm` (for example `npm.cmd run dev`).
- Stop it with Ctrl+C in that terminal (on Windows, answer `Y` to "Terminate batch job").
- On this computer it listens on 127.0.0.1 only (ports 8000 and 5173), so other computers can't reach it. Hosted, Render runs it at its onrender.com address (`render.yaml`, DEP-8).
- Optional settings: `ACCOUNTABLE_API_PORT`, `ACCOUNTABLE_WEB_PORT`, `ACCOUNTABLE_LOG_LEVEL` (default `INFO`), `ACCOUNTABLE_RELOAD=1` (restart the backend when its code changes, for development) and `ACCOUNTABLE_DB` (the SQLite file `npm run seed` and `npm run clear` use).

### Signing in and people

- Signing in uses Supabase Auth. There's no sign-up or password reset in the app: whoever runs Accountable adds each person in Supabase's dashboard (Authentication, Users, Add user, with "Auto Confirm User"), and sets their display name as `name` in the user metadata. Keep "Allow new users to sign up" turned off.
- The menu under your initials, at the end of the top bar, holds the theme (Light, Dark or System) and Sign out. The theme belongs to the browser, not the person.
- Each record keeps who added it and who last changed it. The screens don't show it yet (spec 17.1).

### Sample data, backups and the team's data

- The team's data is only on Supabase. Nobody deletes its records except one at a time in the app: no `npm run clear`, reseeding, or emptying tables in Supabase's dashboard (E-8).
- `npm run seed` and `npm run clear` work only on a local SQLite file, for trying things out. When `DATABASE_URL` is set (in `.env` too) both refuse before asking and change nothing. Both ask "Type yes to continue" first; add `-- --yes` to skip the question.
- **Backups:** Supabase keeps them (dashboard: Database, Backups); the free plan keeps few. Accountable doesn't make backups itself. Restoring one replaces everything there, so only whoever runs Accountable does it, to undo a bad change.
- **Before upgrading:** database upgrades only go forward and run at start-up, so check there's a recent Supabase backup first.

### Logs

- Every request is logged to the terminal and to `backend/logs/accountable.log` (rotated at 5 MB, keeping 3 old files). Lines never contain your data or a token: only the time, a request ID, the method, the path pattern, the status and the time taken.
- When the app shows an error with "Reference: 9f2c", search the log for `9f2c` to find that request.
- Start-up logs the address, the database (the Postgres host, never the user or password), the schema version and whether sample data was loaded.
- `/api/health` answers `{"status":"ok",...}` when the app and its database are working. It needs no sign-in.

### When something goes wrong (runbook)

| Symptom | Action |
|---|---|
| "Accountable needs DATABASE_URL, SUPABASE_URL, ... in .env" | Add the named settings to `.env` (see Install), then run `npm run dev` again |
| "Port 8000 (or 5173) is already in use" | Close the other copy of Accountable, or the program using that port, and run `npm run dev` again. On Windows, a copy left running can be found with `Get-NetTCPConnection -LocalPort 8000,5173 -State Listen` and stopped in Task Manager. |
| "uv not found" or "node not found" (or "needs Node.js 24") | Install them as in "Install" above, open a new terminal, and run `npm run dev` again. |
| "running scripts is disabled" in PowerShell | Use `npm.cmd run dev`. |
| Nobody can sign in | Check `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` in `.env` (or Render's settings), and Supabase's status page. Look for 401s in the log. |
| "Email or password is wrong" for someone who should get in | Check they're in Supabase's Authentication, Users, and confirmed; set a new password there if needed |
| "Your session has ended. Sign in again." | Sign in again: the session ran out, or the person was removed in Supabase |
| "Accountable can't reach its database" | Check Supabase's dashboard: a free project is paused after a week without use, and needs restoring there |
| "Accountable is busy" | Wait a moment and try again |
| Accountable won't start | Read the one line it printed, and look in `backend/logs/accountable.log`. The database is left as it was. |
| "Can't reach Accountable" in the browser | Check the terminal running `npm run dev`. Restart it if it stopped. |
| The first run fails while installing | Check the internet connection and run `npm run dev` again. It only installs what's missing. |
| The hosted app is slow to open | Render's free plan was asleep: wait up to a minute |

### For developers

- `npm test` runs every test (pytest, Vitest, Playwright in the installed Chrome) in test mode: a temporary SQLite database, the test ports 8001 and 5174, and the test sign-in (test people such as `priya@test.example`, password `test`). It never reads `.env`, and refuses to start with `DATABASE_URL` set, so it never reaches Supabase (ADR-027). Unit tests over 1 second fail (NFR-15). `npm test -- backend`, `-- frontend` or `-- e2e` runs one suite.
- `npm run dev:test` starts the app the same way, for looking around or the ui-check agent, at http://127.0.0.1:5174.
- `npm run check` runs every check (formatting, lint, complexity, types, gitleaks, a frontend build checked for secrets, and `npm test` with 80% unit coverage) and fails if any fails. `npm run check:quick` skips the end-to-end tests, and `npm run lint` skips all tests. `npm run format` fixes formatting. gitleaks must be installed (`winget install Gitleaks.Gitleaks`, or `brew install gitleaks`).
- Git's pre-commit hook (lefthook, installed by `npm install`) formats the staged files, then runs lint, types and gitleaks; skip it once with `LEFTHOOK=0 git commit`. Claude Code's hooks are in `.claude/settings.json`: `npm run check:quick` when the agent finishes a turn (blocks once on failure), and no edits to `.env`.
- `npm run audit` checks the npm and Python dependencies for known vulnerabilities.
- `npm run test:perf` times the app at 2× the expected data volume (V-P01).
- `node scripts/run-tests.mjs visual multiuser-screens` saves every screen in both modes, with the sign-in screen and the user menu, to `docs/evidence/2026-11-28-mvp-multiuser/` (V-M04).
- `node scripts/run-tests.mjs visual` saves 1440px screenshots of the dashboard and pipeline to `docs/evidence/2026-11-22-visual/`, for comparing with mockup 1 (V-M04). It also runs `e2e/visual/dark-mode.spec.ts`: six light-mode screens compared pixel for pixel with the baselines in `docs/changes/mvp-darkmode/baseline/` (R94), which isn't part of `npm run check`, so run it by hand before merging a change that touches styles. With `ACCOUNTABLE_SCREENSHOTS=1` it also replaces the approved dark-mode screenshots in `docs/changes/mvp-darkmode/`; without it, they go to `test-results/`.

## Done

- 2026-11-20: Clarified the MVP scope in `docs/intent.md`: delete behaviour, required fields, stage probabilities, Won/Lost handling, pipeline columns, dashboard chart range and organization timelines.
- 2026-11-20: Wrote `docs/spec.md` with the MVP requirements (R1–R84), the brand-based design and the technical design. The project owner accepted all ten decisions in its "Concerns and decisions" section. Added `npm run clear` to `docs/TECH_STACK.md`.

- 2026-11-20: Made three HTML mockups of the dashboard and pipeline in `docs/mockups/` (A: spec layout, B: hero and top navigation, C: focus rail), each with Playwright screenshots. `docs/mockups/README.md` compares them and lists the points they raise for the spec.

- 2026-11-20: The project owner chose mockup B (hero and top navigation). `docs/spec.md` was updated to match: the top bar layout, the hero dashboard, the donut of open value by stage, the pipeline cards and the capped Won and Lost columns. Mockup B was trimmed to MVP scope (no user name, avatar or global search) and re-screenshotted.

- 2026-11-21: Wrote `docs/plan.md`: the files that will change, ten phases of work (0 to 9), the risks and how we handle them, and the unit and end-to-end tests that prove each requirement. No code yet.

- 2026-11-21: Restructured `docs/intent.md` into 14 sections, from business context to approval, after interviewing the product owner. Assumptions and proposed targets are marked as such. The product owner approved it the same day.
- 2026-11-21: Rewrote `docs/spec.md` as version 2.0, in 18 sections across five areas, keeping the R1–R84 IDs. It adds architecture, the API and data contracts, security, failure handling, observability, deployment, engineering standards, an ADR log and a Definition of Done. The product owner approved it, including C-2: the pipeline's Won and Lost columns show only deals closed this calendar month. Mockup B's screenshot still labels those columns "12 months".
- 2026-11-21: Refreshed `docs/plan.md` against spec 2.0. It now uses the spec's IDs (AC/SC, V and ADR). It adds the files for migrations, errors, security, logging, the error boundary and performance, and the tests for them. The phases are updated (guard rails in phase 0, hardening and release in phases 8 and 9), and the risks now include IPv6 `localhost`, the Host and Origin checks, Alembic with SQLite, `closed_at`, and backing up WAL files.
- 2026-11-21: The earlier mockups (A, B and C) were removed. Made two new mockups of the dashboard and pipeline that follow spec 2.0 and the brand: `docs/mockups/1-spec-reference/` and `docs/mockups/2-lanes-and-tiles/`, each with Playwright screenshots and no console errors. `docs/mockups/README.md` compares them and lists the points they raise for the spec: the badge contrast rule, and the visual reference path in spec 3.9 and the plan.

- 2026-11-21: The product owner chose mockup 1 (`docs/mockups/1-spec-reference/`) as the visual reference. `docs/spec.md` (references, 3.9, NFR-9, V-M04, ADR-012) and `docs/plan.md` now point to it. 
- 2026-11-21: Settled the badge contrast contradiction (ADR-017). Badges stay at 12px, and those with white text use the darker `--raspberry-text` or `--cerulean-text` fill. The spec's section 3.9 and both mockups were updated, and the screenshots re-taken.
- 2026-11-21: Rewrote `docs/plan.md` as version 3.0, a draft awaiting engineer approval:
  - a repository baseline and file-level inventory
  - 30 tasks in six phases, each with objective, files, steps, constraints, verification, evidence, exit and escalation
  - optional parallel streams
  - a 24-item risk register
  - proof with commands and requirement-to-test traceability

  Five decisions (E-1 to E-5) need the engineer's answer before work starts. No application code has been written.
- 2026-11-21: The engineer approved `docs/plan.md`, with E-1 to E-4 as recommended and E-5 changed: the build log is a separate file, `docs/build_logs.log`, tracked through one exception line in `.gitignore`. Phase 0 is done (checkpoint C0). Node 24.16, uv 0.11 and Chrome 157 are present and the ports are free. Python 3.12 isn't installed, and uv downloads it on the first `uv sync`. Evidence is in `docs/build_logs.log`.

- 2026-11-21: Phase 1 is done (checkpoint C1, on Windows). `npm run dev` installs what's missing and starts the empty app at `http://127.0.0.1:5173`. `npm test` (pytest, Vitest, Playwright on a temporary database) and `npm run lint` pass. The backend has config with an injectable clock, logging, the error format, the Host, Origin, size and JSON checks, the schema by Alembic migration `0001_initial`, the business rules and the API contract. The frontend has the top bar, tokens, bundled fonts, an error boundary and the API client. The engineer approved six extra frontend dev packages, the dashboard item shapes, and `closed_at` for deals created closed (plan 1.4 and `docs/build_logs.log`). On this machine, PowerShell blocks `npm.ps1`, so type `npm.cmd run dev` there.
- 2026-11-21: Verification run after checkpoint C1. Everything passed: `npm test` (238 backend, 12 frontend, 1 e2e), `npm run lint`, backend coverage 93% (`rules.py` 100%), an ad hoc frontend build, `npm audit` and `pip-audit`. A failing test in any suite makes `npm test` exit 1. Windows Application Control blocks `pip-audit.exe`, so use `uv run python -m pip_audit`. `AGENTS.md` now documents `npm test`. Outputs are in `docs/evidence/2026-11-21-verification/`.

- 2026-11-21: Phase 2 is done (checkpoint C2, on Windows). The backend now has the full API in spec 5: organizations, contacts, deals and activities, timelines, delete-impact, `/move` (one code path with `PATCH` for stage effects) and the dashboard. A new database starts with sample data built from mockup 1's names, and `npm run seed` and `npm run clear` reset or empty it (they ask first, or take `-- --yes`, and work while the app runs). `npm test` (370 backend, 12 frontend, 1 e2e) and `npm run lint` pass. Evidence is in `docs/build_logs.log`.

- 2026-11-21: Phase 3 is done (checkpoint C3, on Windows). The frontend now has the Organizations, Contacts and Deals tables (search, sort, 25 per page, side-panel forms with inline adds, deletes with counts), record pages with timelines and "Log activity", the pipeline board (drag by mouse or keyboard, optimistic moves with rollback, reload on 409, Won and Lost for this month) and the dashboard as in mockup 1. `npm test` (370 backend, 106 frontend, 31 e2e) and `npm run lint` pass. Impact notes (no behaviour change): styles and two tokens added to `global.css`/`tokens.css`, Vite pre-bundles its packages so a fresh clone has no console error, and `e2e/fixtures.ts` lets a test accept the one error line it causes on purpose. Open: the e2e browser clock is fixed while the test backend uses the real clock (see `docs/build_logs.log`).

- 2026-11-21: Phase 4 is done (checkpoint C4, on Windows): security (V-S01–V-S10, `npm run audit` clean), performance at 2× the intent's volume (`npm run test:perf`, every p95 under NFR-1–NFR-3), reliability (reload, killed-backend restart, seed/clear, timeout, 503, offline banner, V-M03 crash test by hand with no loss), keyboard-only use and no sideways scroll at 1024/1280px, and 99% coverage of `rules.py` and `services/`. Two fixes: a keyboard-moved pipeline card keeps its focus, and wide tables no longer make the page scroll sideways at 1024px. The engineer chose a test-only fixed backend clock (`ACCOUNTABLE_FIXED_NOW`, set only by `npm test`) so e2e results don't depend on the day. `npm test` (388 backend, 106 frontend, 47 e2e) and `npm run lint` pass. Impact notes (no app behaviour change): `scripts/run-tests.mjs` and `playwright.config.ts` gain the perf mode and the fixed clock; `e2e/fixtures.ts` checks the clocks match; `activities.spec.ts` and `pipeline.spec.ts` (Phase 3) were steadied; new `backend/tests/test_perfdata.py` and `test_config.py`. Evidence is in `docs/build_logs.log`.

- 2026-11-22: Phase 5's agent work is done (T5.1–T5.5, on Windows); checkpoint C5 is not reached yet. A fresh clone's first `npm run dev` installed everything and started in 15 s; the second run, with outbound traffic blocked, needed no install and started in 4 s; the app can't be reached on the LAN addresses (V-M02, Windows). Screenshots at 1440px compared with mockup 1 (V-M04, `docs/evidence/2026-11-22-visual/`): "Add deal" now has its "+" and card "organization · contact" wraps to two lines. This file now has the install, run, seed, clear, backup, restore, logs and runbook sections. The V-M01 walkthrough found one defect, now fixed with a test: deleting from a record's own page showed "no longer exists" with 404 console errors instead of going back to the list. `npm test` (388 backend, 106 frontend, 48 e2e), `npm run lint`, `npm run audit` and `npm run test:perf` pass, and coverage is 99%. Impact note (tooling only, no app behaviour): `playwright.config.ts` and `scripts/run-tests.mjs` gain a `visual` mode (`node scripts/run-tests.mjs visual`) so `e2e/visual/compare.spec.ts` can run. Evidence and the full difference and finding lists are in `docs/build_logs.log` (T5.1–T5.5).

- 2026-11-22: The engineer used and approved the app (AC9, SC5). Phases 2 to 5 were committed together as "Build: phases 2-5" (b8442d5, since their changes overlap in the same files), and tagged `v0.1.0` (annotated, local, not pushed).
- 2026-11-22: Rewrote the review policy as `docs/REVIEW.md` (it was the untracked `docs/Review.md`) in the 14-section structure, keeping only what applies to Accountable. It has eight review passes, P0–P3 severity, a report format and merge criteria. The engineer approved it the same day, and asked for an independent review of `build-mvp` against `main`. Also re-ran the checks on 22 Nov: `npm test` (388 backend, 106 frontend, 48 e2e), `npm run lint` and `npm run audit` all pass.

- 2026-11-22: Reorganized the docs for future changes (no code changed). `docs/intent.md` and `docs/plan.md` moved, unchanged, to `docs/changes/mvp/`. `docs/spec.md` now describes the whole product as it stands: it takes in the problem, users and scope from the intent, holds AC1–AC9 and SC1–SC5 (section 1.4), records the plan's engineering decisions E-1 to E-5 and D-2, D-3 (section 16.3), lists known gaps (section 17.1), and no longer defers to the intent; its MVP Definition of Done stays in the plan. `AGENTS.md` now says to read the spec first and only the current change's folder, `docs/changes/<branch name>/`. `docs/REVIEW.md` now asks reviewers to flag code the spec doesn't describe, and points at the change folder.
- 2026-11-23: Change `build-mvp-harness`: `npm run check` is the quality gate. It runs Prettier, ESLint (TypeScript strict, React Hooks, jsx-a11y), complexity 15 (ESLint and ruff C901), tsc, ruff, ty, gitleaks (history and working tree, `.env` allowed while git-ignored) and `npm test` with 80% unit coverage; `npm run check:quick` skips e2e. Fixes with no behaviour change: ty's 13 type errors, four React components split below complexity 15, and the pipeline card's role stated for the a11y rules. New frontend unit tests take coverage over all of `src/` from 52% to 98% of lines. `npm run check` passes (388 backend, 226 frontend, 48 e2e). Evidence in `docs/build_logs.log` and `docs/evidence/2026-11-23-check/`.
- 2026-11-25: Change `mvp-darkmode` started. `intent.md` and `plan.md` are approved, and `docs/spec.md` describes the product with dark mode (R90–R95, ADR-018, ADR-019). T0 is done: six light-mode baselines in `docs/changes/mvp-darkmode/baseline/`, compared by `node scripts/run-tests.mjs visual dark-mode`, so later tasks can prove light mode is unchanged (R94). T1 is done: fills and text on fills use new fixed tokens (`--midnight`, `--cerulean-strong`, `--raspberry-strong`, `--overlay`), no color is written outside `tokens.css`, and light mode still matches the baselines pixel for pixel. The new `styles/tokens.test.ts` checks contrast and literal colors. It found one light-mode gap that predates this change (Raspberry text on a hovered row, 4.47:1), now listed in spec 17.1. T2 is done: `tokens.css` has the dark values, `lib/theme.ts` reads, saves and applies the choice, and an inline script in `index.html` applies it before the first paint. Dark mode works when `accountable.theme` is set to `dark` by hand, and light mode is still unchanged.
- 2026-11-26: Change `mvp-darkmode`, phases 4 to 8 (T3–T7, committed in `2c0841d` with the first review's fixes).
  - The toggle is in the top bar on every page.
  - A walkthrough of every screen in both modes added `--line`, for field outlines and dashed lines, and `--raised`, for menus, side panels, dialogs, tooltips, lifted cards and secondary buttons. Both are unchanged in light mode.
  - The new `e2e/theme.spec.ts` (V-E13) passes. It fails if the save or the inline script is removed.
  - The four screenshots are in `docs/changes/mvp-darkmode/`, and light mode still matches the T0 baselines pixel for pixel.
  - Found along the way, predating this change: secondary buttons showed no focus ring, in either mode. At first only the toggle was fixed; at the product owner's request every secondary button now has the ring (see below).
  - The product owner approved the dark palette on 26 Nov 2026 (ADR-019).
  - At the product owner's request, every secondary button now shows the focus ring when focused, in both modes (a light-mode change they approved). V-E11 now checks for the ring itself, since it used to count any shadow.
- 2026-11-26: Change `mvp-darkmode`: an independent review (CHANGES REQUIRED) found two P1s and five P2s; all are fixed except REV-002, the branch name, which is the engineer's.
  - REV-001 (P1): when site data is blocked, reading `localStorage` itself threw outside the `try`, so the toggle stuck. It now reads storage inside the `try`, and updates its state before saving. Unit and end-to-end tests cover it.
  - REV-003: the dark `--line` is now `#62828E`, so field outlines reach 3:1 on side panels too. `pipeline-dark.png` was retaken, and the new line color needs the product owner's look.
  - REV-004: chart tooltip items are in ink instead of their series colors, which were too light on white (approved as part of the review fixes).
  - REV-005: spec 17.1 now names every place the light-mode Raspberry gap shows.
  - REV-006: the dark contrast checks fail, rather than skip, if the dark block can't be found.
  - REV-007: the visual suite no longer overwrites the approved screenshots unless `ACCOUNTABLE_SCREENSHOTS=1` is set, and the top bar was checked at 1024px and 1280px.
  - REV-002: fixed by keeping the branch `mvp-darkmode` (the product owner's choice) and renaming the change folder to `docs/changes/mvp-darkmode/`, with every reference updated.
  - Still open: `main` doesn't contain `build-mvp-harness`, so the merge target is the engineer's decision.
- 2026-11-26: Change `mvp-darkmode`: a second independent review (CHANGES REQUIRED) confirmed REV-001 to REV-007 fixed (REV-007 partly: the R94 proof is still six screens, now stated) and found REV-008 (P1) and REV-009 to REV-012. All five are fixed. REV-008: the toggle's padding lost to `.btn`'s, squeezing its 18px icon to 8px; it's now `.btn.theme-toggle`, with an end-to-end size check, and the four screenshots are retaken. REV-009: muted ink on the light page (4.15:1) is in spec 17.1 and pinned in the token test. REV-010: ADR-019 says the new `--line` and icon await the product owner's look. REV-011: these docs. REV-012: an end-to-end scroll check.
- 2026-11-26: Harness improvement from the mvp-darkmode change (docs/IMPROVE.md). `npm run check` gains two checks (`scripts/check-conventions.mjs`): the branch has its change folder, and no test is skipped. AGENTS.md now asks for a probe against the real failure for each new test, Playwright assertions for what a person sees, kept walkthrough evidence, and foreground gate runs. REVIEW.md saves review reports in the change folder (this change's are `review-1.md` and `review-2.md`). The engineer decided the R94 visual comparison stays outside the gate, since its screenshots depend on the machine: it's run by hand before merging (REVIEW.md 13C).
- 2026-11-26: Change `mvp-subagents`: two project subagents in `.claude/agents/`, both on Sonnet (spec ENG-12). `reviewer` reviews a branch with `docs/REVIEW.md` and runs the checks, saves its report as `docs/changes/<branch>/review-<n>.md` and returns the findings by severity, changing no other file. `ui-check` screenshots each page of the running app with the Playwright MCP server into `.playwright-mcp/` and reports what's off-brand or broken, changing no code or data.
- 2026-11-26: Split `docs/spec.md` by product area, with no change to what it says. `docs/spec.md` is now a short summary with an index of 18 area files in `docs/specs/` (for example `deals.md`, `pipeline.md`, `look-and-feel.md`, `api.md`), which hold every section word for word, with the same section numbers and IDs, so references such as "spec 5.6" in the code still resolve through the index. AGENTS.md: read `docs/spec.md` first, then only the area files a change touches, and keep the affected files current in the same change. `docs/REVIEW.md` (1.1) names the area file behind each spec check and checks that a change kept its area files and the index current. The reviewer and ui-check agents read the area files.
- 2026-11-26: Change `mvp-multiuser`: the spec now describes the product with the change in it, before any code. Two new area files, `docs/specs/users.md` (3.11 sign-in and the user menu, 3.12 who added and changed each record, R100–R115) and `docs/specs/search.md` (3.13, R120–R125). Updated: the overview (AC10–AC15), look and feel (top bar, user menu, search box, sign-in screen, R90–R96 with System), records, sample data, journeys (WF-11–WF-16), deals, the API (401, `/api/me`, `/api/search`, test sign-in), data (Postgres, `users`, who added and changed), architecture (Supabase, Render), security (SEC-13–SEC-18), reliability (REL-13, REL-14), nonfunctional (NFR-14, NFR-15), operations (DEP-8–DEP-11), testing, engineering and governance (A-9–A-11, ADR-020–ADR-026, E-6, E-7). Open points are in spec 16.5 and the build log.
- 2026-11-26: Added `docs/architecture/high-level-architecture.md`: a C4 level 2 container diagram (Mermaid) of the hosted app as the spec describes it after `mvp-multiuser`, a runtime-environments diagram, and notes on components, flows, trust boundaries, data, reliability, extensibility, operations and open points. It marks what exists in `v0.1.0` and what is only planned, and adds no decisions. Both diagrams are exported beside it as SVG and PNG.

- 2026-11-27: Change `mvp-multiuser`, part D (the database), uncommitted. `npm run dev` now connects to Postgres on Supabase from `DATABASE_URL` in `.env` (pg8000, TLS without a certificate check, a pool of 5, 10 s timeout, 5 s `lock_timeout`), and refuses to start without it. Every test path (`npm test`, `check`, `check:quick` and the Stop hook, `test:perf`, the visual suite) runs in test mode on a temporary SQLite file. In test mode `.env` is never read and `DATABASE_URL` is refused by the test runner, Playwright's config, pytest's conftest and the backend; probes pointing each path at the Supabase host all stopped before connecting. `npm run seed`, `npm run clear` and perfdata refuse `DATABASE_URL`. A lost database answers 503 `database_unavailable`. New `test_database_choice.py` (V-B18), ADR-027, ADR-028 and E-9 in the spec. `npm run check` passes (412 backend, 253 frontend, 59 e2e). The engineer then dropped the certificate check (ADR-028): no CA file is needed. The first start on Supabase (plan D6) worked: it created the tables (schema `0001_initial`) and loaded the sample data (12 organizations, 40 contacts, 45 deals, 150 activities). It is slow from this computer to the Sydney pooler: the load took about 8.5 minutes and the first health checks took several seconds, so request times against Supabase still need measuring. Evidence in `docs/build_logs.log`.
- 2026-11-27: Fixed the dashboard on Supabase (500, Postgres error 42803). The monthly figures grouped by `substr(closed_at, 1, 7)` with its 1 and 7 sent as separate parameters in SELECT and GROUP BY, which SQLite accepts and Postgres refuses. They're now written into the SQL. New test V-B19 compiles the query for Postgres. All 28 SELECTs the GET endpoints run were captured on SQLite and run read-only on Supabase without error. Writes (create, edit, move, delete) aren't checked on Postgres yet (V-M08). `npm run check` passes.
- 2026-11-27: Change `mvp-multiuser`, plan approved (phases 0-8), phases 1-4 built, uncommitted. Every API route but health needs a Supabase or test token (`app/auth.py`), every record keeps who added and last changed it (migration `0002_people`, which on SQLite now runs with foreign keys off and the links checked, after the tests caught a table copy deleting activities), `GET /api/search` matches with `casefold()`, and the browser signs in with Supabase Auth, or with the test sign-in in test mode, behind a sign-in screen. Unit tests over 1 second fail the run (NFR-15). `npm run check` passes (502 backend, 282 frontend, 65 e2e). Next: phase 5 (the user menu and System theme). Migration `0002` hasn't run on Supabase yet: the plan does that in phase 8, after a backup. Evidence and probes in `docs/build_logs.log`.
- 2026-11-28: Change `mvp-multiuser`, phase 5 (the user menu with Light, Dark and System, and Sign out) and phase 7 (the backend serves the built page, `npm run build` and `npm run start`, Render settings, `render.yaml`, the built frontend checked for secrets in `npm run check`, `npm run dev:test` for the ui-check agent) built, uncommitted. The engineer left phase 6 (showing who added a record, and the search box) out of this change: spec 17.1 lists it. `npm run check` passes (533 backend, 283 frontend, 67 e2e). **Before `npm run dev` works again**, `.env` needs `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` (Supabase dashboard, Project Settings, API); `npm run dev` says so. Next: phase 8, the checks by hand, including migration `0002` on Supabase after a backup.
- 2026-11-29: `build-mvp` is now the main branch for this app (the engineer's decision): every change merges into it, so `npm run check` no longer asks it for a change folder, and the reviewer compares against it. Every local branch (`main`, `mvp-multiuser`, `week1day2-end`) is already in it. Render's deploy timed out because its internal health check (`Host: accountable-avhz.onrender.com:10000`) got 403 from SEC-2: the service's address on its own port is now accepted, and `render.yaml` has this service's address and `/api/health`.

## Release notes: v0.1.0 (22 Nov 2026)

The first release of Accountable: a local sales CRM for one salesperson.

- Organizations, contacts and deals, with search, sort, paging, side-panel forms, inline adds, and deletes that show what they'll affect.
- Record pages with linked records and timelines of activities and stage changes. Activities can have follow-ups, which can be marked done.
- A pipeline board: drag by mouse or keyboard, probabilities and totals update at once, and Won and Lost columns show this month's deals.
- A dashboard: the figures, revenue won by month, the sales funnel, deals won and lost, open value by stage, follow-ups and recent activity.
- Sample data on first run, `npm run seed` and `npm run clear`, local only (127.0.0.1), and works offline once installed.
- Known open items: V-M02 not yet run on macOS and Linux, or on Windows with Wi-Fi off; V-M05 (someone new) not yet run; the differences listed in `docs/build_logs.log` (T5.2, T5.4) accepted as they are.

## Next

- Change `mvp-darkmode`: run `node scripts/run-tests.mjs visual dark-mode` before merging, and the engineer decides the merge target (`main` doesn't contain `build-mvp-harness`). The product owner approved the retaken screenshots on 26 Nov 2026.
- Run V-M02 on macOS and Linux, and on Windows with Wi-Fi off (commands in `docs/build_logs.log`, T5.1), and record the results here.
- Have someone new try the SC1 questions (V-M05, questions in T5.4).
- Two weeks of real use to check SC2 to SC4 (V-M06).
- Open review findings (`docs/reviews/review-report.md`), each a small product change of its own: REV-001, block board drops and follow-up ticks while offline (REL-7, spec 17.1), with a Vitest case each; REV-002, remove the unused `@dnd-kit/sortable` from `frontend/package.json` and Vite's `optimizeDeps`. REV-003 (coverage gate) and REV-004 (governance docs committed) are done.
- Possible later changes from Phase 5: two source names on dashboard rows (needs a contract change), Cerulean follow-up links, a richer won/lost history in the sample data, the Deals table's default sort, and distinct names for the pipeline's "Add deal" buttons.
