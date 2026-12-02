# Review 1: mvp-copilot

## A. Summary

- Branch `mvp-copilot`, base `build-mvp`. The work is uncommitted, so the working tree was reviewed (44 changed tracked files, plus the untracked `backend/app/copilot/`, `backend/app/routers/copilot*.py`, the copilot tests, `frontend/src/components/copilot/`, `frontend/src/api/copilot.ts`, `frontend/src/lib/copilot.ts`, `e2e/copilot*.ts`, `docs/specs/copilot.md` and `docs/changes/mvp-copilot/`).
- Spec and plan: R130-R147, SEC-19 to SEC-22, REL-15, REL-16, NFR-16, ADR-029 to ADR-032, A-12, A-13, section 5.7, `docs/changes/mvp-copilot/intent.md` and `plan.md`.
- Evidence inspected: the code and tests above, `docs/build_logs.log` (the five mvp-copilot entries), `docs/STATUS.md`, the spec diff (16 files), and my own runs in section C.
- Inputs: `intent.md`, `plan.md` and the spec are present and current. `docs/spec.md` and the area files describe the product with the copilot. Missing: the change's evidence folder (ui-check, V-M09), already known. There is no `docs/IMPROVE.md` entry yet, already known.
- Review result: the design holds. The copilot reads only through `GET`s in-process (with the token), and the module's import boundary is tested. The backend returns a change as a proposal and the browser sends it after `isAllowedChange`. The key is kept out of repr, logs and the bundle. I found no P0. One P1: the R94 visual comparison, a mandatory check for a change that touches styles, fails. Three P2s.

## B. Findings

REV-001  P1  Testing / Verification
Location: `e2e/visual/dark-mode.spec.ts:41-79`, baselines in `docs/changes/mvp-darkmode/baseline/*.png`; the cause is `frontend/src/components/TopBar.tsx` (the new Copilot button).
Issue: `node scripts/run-tests.mjs visual` fails 6 of 16: R94 dashboard, pipeline, deals table, deal page, add-deal panel and delete dialog "in light mode is unchanged". The failing diff for the pipeline screen (`test-results/dark-mode-R94-pipeline-in-light-mode-is-unchanged/mvp-darkmode/baseline/pipeline-diff.png`) is red only at the top-right of the top bar, where the Copilot button now sits (about 3,850 pixels, ratio 0.01). So the cause is the intended new button, but the baselines weren't retaken and the change doesn't say so.
Evidence: `docs/STATUS.md:85` says to run the visual suite by hand before merging a change that touches styles, and REVIEW.md 13C lists it for this change (it edits `global.css` and the top bar). The build log's mvp-copilot entries don't mention the visual run.
Impact: a required check fails, so R94 "light mode is unchanged" can't be shown for the merge. If the baselines aren't retaken, the next change's visual run fails for the same reason.
Recommendation: confirm the diffs are only the Copilot button (I saw that for the pipeline; check the other five), then retake the six baselines as the approved light-mode reference (needs the engineer's approval, as the darkmode screenshots did), and record it in the build log.
Requirement: R94, REVIEW.md 13C
Disposition: Open

REV-002  P2  Functional
Location: `frontend/src/lib/copilot.ts:linkSegments` (uses `rest.indexOf(link.name)`), `backend/app/copilot/conversation.py:Question.reply` (`name in text`).
Issue: record links are placed by plain substring match, with no word boundary. A record whose name is a short word or a prefix of other text becomes a link inside a longer word or a different record's name.
Evidence: with a contact "Ann" in the records the model looked up and a reply "Annual support plan is due 9 Jan 2026", `"Ann" in text` is true, the link is returned, and `linkSegments` links the first three letters of "Annual" to the contact's page. The longest-name-first sort only helps when both names were seen.
Impact: a wrong link in an answer (R136 says a record it names is a link to that record).
Recommendation: match whole names only (word boundaries), on the backend (which links it returns) and in `linkSegments`, and add a test with a name that is a prefix of another word.
Requirement: R136
Disposition: Open

REV-003  P2  Functional / Reliability
Location: `frontend/src/components/copilot/CopilotPanel.tsx` ("New conversation" button, `send`), `frontend/src/lib/copilot.ts` (`settle`, `cancelOpen`).
Issue: a card in the `sending` state isn't cancelled or protected. If the person presses "New conversation" while a confirmed change is in flight, the conversation is cleared, the change still completes on the server, and `settle` finds no card, so nothing tells the person "Done." or the error and the copilot is never told (R143). Likewise a new question sent while the card is `sending` goes out without a `change_result` for it.
Evidence: `case "clear": return []` and `settle` returns the conversation unchanged when the target is missing; `ask` calls `cancelOpen`, which returns early unless `state === "open"`.
Impact: a change the person confirmed is made with no visible result, and the next answer doesn't reflect it.
Recommendation: disable "New conversation" and the question box while a card is `sending` (or hold the clear until it settles), with a test.
Requirement: R140, R143
Disposition: Open

REV-004  P2  Reliability
Location: `frontend/src/api/copilot.ts:COPILOT_TIMEOUT_MS` and `backend/app/copilot/model.py:QUESTION_SECONDS`, both 60 s.
Issue: the browser and the backend give up at the same 60 s, so a slow model almost always ends in the browser's timeout, which has no reference. R146 and OBS-3 promise "Reference: 9f2c" for a model that takes too long. The backend's 502 (with the request ID) arrives only if it wins that race, and its own timer starts after the browser's.
Evidence: `copilotErrorMessage` shows a reference only for an `ApiError` that has one; a browser timeout has none.
Impact: for the commonest failure of the free models (slow answers), the person gets no reference to quote and the log line can't be matched to the report.
Recommendation: give the backend's limit a few seconds less than the browser's (for example 55 s against 60 s) so the 502 with its reference arrives first, and state the numbers in REL-15.
Requirement: R146, REL-15, OBS-3
Disposition: Open

REV-005  P2  Testing
Location: `e2e/layout.spec.ts` (V-E12), known item.
Issue: not new: the layout test can't catch content hidden under the fixed panel at 1280px. Listed here only so the report is complete; it's tracked by the engineer already.
Requirement: R131, V-E12
Disposition: Open (known)

## C. Verification status

| Check | Command | Result |
|---|---|---|
| Quality gate | `npm.cmd run check` | Not completed here. 15 of 16 checks pass (Prettier, ESLint, tsc, ruff format and check, ty, gitleaks both, change folder, no skipped tests, frontend build, built frontend holds no secret). The last step, "All tests, coverage gates", failed at the first backend test: `uv` couldn't spawn `pytest` ("An Application Control policy has blocked this file", os error 4551). That is this machine's policy, not a test failure, and it stops before coverage is measured. The coverage thresholds were not verified by me. |
| Backend tests, run another way | `uv run python -m pytest` on the copilot tests, `test_logging.py` and `test_security.py` | Run and passed (all selected tests). The rest of the backend suite (630 tests) and its coverage were not run by me. |
| Frontend tests | `node scripts/run-tests.mjs frontend` | Run and passed: 315 tests, 37 files. |
| End-to-end | `node scripts/run-tests.mjs e2e` | Run and passed: 81 tests. |
| Security | `npm.cmd run audit` | Failed: `npm audit` reports the critical cross-spawn advisory GHSA-ghv9-86vm-4v8m (known, predates the change), and stops before pip-audit. `uv run python -m pip_audit` on its own: no known vulnerabilities. The new dependency `httpx>=0.28` (moved from dev to runtime) is clean. |
| Performance | `npm.cmd run test:perf` | Run and passed (5 tests; deals search p95 54 ms against 100 ms). |
| Visual | `node scripts/run-tests.mjs visual` | Run and failed: 10 passed, 6 failed (REV-001). `ACCOUNTABLE_SCREENSHOTS` was not set. |

## D. Outstanding risks

- The full `npm run check` could not be completed on this machine (pytest is blocked), so the backend-wide count and the coverage gates rest on the implementing session's earlier run (630 backend), not mine.
- Real model behavior is untested: V-M09 (real OpenRouter questions) is still to do, and with `openrouter/free` the tool-call support and the no-made-up-figures rule (R134, R135) can't be proved by the stand-in (A-13).
- Cost and abuse: any signed-in person can ask without a limit, and one question can make up to 10 model calls. The spec doesn't ask for a limit; it matters only if a paid model is set.
- Prompt injection is bounded by design (a card needs the person's confirm), but the card text (summary and fields) comes from the model for the one thing the server can't verify: which record the person meant. The card does show the record's name from the API.
- ui-check and the harness note in `docs/IMPROVE.md` are still to do (known).

## E. Decision

**CHANGES REQUIRED.** REV-001 is open: a mandatory check (the R94 visual comparison) fails, and the engineer's approval of retaken baselines is needed. The P2s don't block. This is a recommendation, not approval.
