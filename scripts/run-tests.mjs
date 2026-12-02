// The single verification entry point: `npm test` (ENG-7, spec 13.2).
// Runs pytest, then Vitest, then Playwright, stopping at the first failure with a nonzero exit.
// Every run gets a temporary database and the test ports (DEP-1). The real database,
// backend/data/accountable.db, is refused (RK-23). So is Supabase (ADR-027, spec 13.2): the run refuses
// to start when DATABASE_URL is set or ACCOUNTABLE_TEST_DB isn't a file, drops the Supabase settings,
// and sets test mode (ACCOUNTABLE_TEST_AUTH_KEYS, SEC-17), in which the backend never reads .env and
// refuses DATABASE_URL. Every test path goes through here: npm test, check, check:quick, test:perf,
// the visual suite and the Stop hook.
//
// Usage: npm test [-- backend|frontend|e2e ...] [-- extra args for that one suite]
//   npm test                     all three suites
//   npm test -- backend          pytest only
//   npm test -- e2e smoke        Playwright, with "smoke" passed on as a filter
//   npm test -- unit             pytest and Vitest, without Playwright
//   npm test -- --coverage       also measure unit test coverage, failing under 80% (pytest-cov and
//                                Vitest's v8 coverage; thresholds in pyproject.toml and vitest.config.ts),
//                                and under 90% for backend/app/rules.py and services/ (spec 13.2)
//   npm run test:perf            (= run-tests.mjs perf) V-P01 only: fills the temporary database with
//                                2 x the intent's volume (app.perfdata), then runs e2e/perf/ (T4.2).
//                                Not part of `npm test`.
//   node scripts/run-tests.mjs visual   V-M04 screenshots only: e2e/visual/ at 1440px, saved to
//                                docs/evidence/2026-11-22-visual/ for comparing by eye (T5.2). Not part of `npm test`.
// Node built-ins only, and no shell, so it behaves the same on Windows, macOS and Linux.

import { spawnSync } from "node:child_process";
import { generateKeyPairSync, randomBytes } from "node:crypto";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const DEFAULT_DB = resolve(root, "backend", "data", "accountable.db");
const SUITES = ["backend", "frontend", "e2e"];
const GROUPS = { unit: ["backend", "frontend"] };

const allArgs = process.argv.slice(2);
const coverage = allArgs.includes("--coverage");
const args = allArgs.filter((arg) => arg !== "--coverage");
const perf = args[0] === "perf";
const visual = args[0] === "visual";
const named = SUITES.includes(args[0]) ? [args[0]] : GROUPS[args[0]];
const suites = perf ? ["perfdata", "perf"] : visual ? ["visual"] : (named ?? SUITES);
// With coverage, the backend run is followed by spec 13.2's stricter gate on the business rules.
const chosen = coverage
  ? suites.flatMap((s) => (s === "backend" ? ["backend", "backend-core-coverage"] : [s]))
  : suites;
const extra = perf || visual || named ? args.slice(1) : args;
const backendCoverage = coverage ? ["--cov"] : [];
const frontendCoverage = coverage ? ["--coverage"] : [];

function refuse(message) {
  console.error(message);
  process.exit(2);
}

// Never print either value: DATABASE_URL holds the database password (SEC-9).
if ((process.env.DATABASE_URL ?? "").trim()) {
  refuse(
    "Refusing to run the tests with DATABASE_URL set. The tests only use a temporary local SQLite file, " +
      "never Supabase: unset DATABASE_URL in this terminal and run them again.",
  );
}
if (/^[a-z][a-z0-9+.-]*:\/\//i.test(process.env.ACCOUNTABLE_TEST_DB ?? "")) {
  refuse("Refusing to run the tests: ACCOUNTABLE_TEST_DB must be a local file path, not a database address.");
}

const tempDir = mkdtempSync(join(tmpdir(), "accountable-test-"));
const testDb = resolve(process.env.ACCOUNTABLE_TEST_DB || join(tempDir, "test.db"));
if (testDb.toLowerCase() === DEFAULT_DB.toLowerCase()) {
  console.error(`Refusing to run the tests against the real database (${DEFAULT_DB}).`);
  process.exit(2);
}

function testAuthKeys() {
  const { privateKey } = generateKeyPairSync("ec", { namedCurve: "P-256" });
  const jwk = privateKey.export({ format: "jwk" });
  const kid = `test-${randomBytes(6).toString("hex")}`;
  return JSON.stringify({ keys: [{ ...jwk, kid, alg: "ES256", use: "sig" }] });
}

// The tests never reach Supabase or OpenRouter (section 13.2): their settings are dropped from the environment.
const {
  DATABASE_URL: _url,
  SUPABASE_URL: _supabase,
  SUPABASE_PUBLISHABLE_KEY: _key,
  OPENROUTER_API_KEY: _openrouter,
  ACCOUNTABLE_COPILOT_MODEL: _model,
  ...inherited
} = process.env;
const env = {
  ...inherited,
  // Test mode (SEC-17, ADR-025): an ES256 key pair made for this run, as a JWK set. The backend signs test
  // tokens with it and checks them with its public part, the same check real tokens get.
  ACCOUNTABLE_TEST_AUTH_KEYS: testAuthKeys(),
  ACCOUNTABLE_DB: testDb,
  ACCOUNTABLE_API_PORT: "8001",
  ACCOUNTABLE_WEB_PORT: "5174",
  ACCOUNTABLE_RELOAD: "",
  ACCOUNTABLE_PERF: perf ? "1" : "",
  ACCOUNTABLE_VISUAL: visual ? "1" : "",
};

// The end-to-end and performance runs fix the backend's clock at the browser's fixed time
// (FIXED_NOW in e2e/fixtures.ts), so "today" and "this month" agree on any day (engineer's decision,
// Phase 4). pytest fixes its own clock, and `npm run dev` never sets this.
const E2E_FIXED_NOW = "2026-11-21T14:30:00";
const browserSuites = new Set(["e2e", "perfdata", "perf", "visual"]);

const node = process.execPath;
const commands = {
  // `python -m pytest`, not the pytest.exe launcher, which Windows Application Control can block (AGENTS.md).
  backend: ["uv", ["run", "python", "-m", "pytest", ...backendCoverage, ...extra], root],
  // Spec 13.2: rules.py and services/ at least 90% of lines, from the data the backend run just wrote.
  "backend-core-coverage": [node, [join(root, "scripts", "core-coverage.mjs")], root],
  frontend: [
    node,
    [join(root, "node_modules", "vitest", "vitest.mjs"), "run", ...frontendCoverage, ...extra],
    join(root, "frontend"),
  ],
  e2e: [node, [join(root, "node_modules", "@playwright", "test", "cli.js"), "test", ...extra], root],
  perfdata: ["uv", ["run", "--no-sync", "--directory", "backend", "python", "-m", "app.perfdata"], root],
  perf: [node, [join(root, "node_modules", "@playwright", "test", "cli.js"), "test", ...extra], root],
  visual: [node, [join(root, "node_modules", "@playwright", "test", "cli.js"), "test", ...extra], root],
};

let status = 0;
try {
  for (const suite of chosen) {
    const [command, commandArgs, cwd] = commands[suite];
    console.log(`\n=== ${suite} tests (database ${testDb}) ===\n`);
    const suiteEnv = browserSuites.has(suite) ? { ...env, ACCOUNTABLE_FIXED_NOW: E2E_FIXED_NOW } : env;
    const result = spawnSync(command, commandArgs, { cwd, env: suiteEnv, stdio: "inherit" });
    if (result.error) {
      console.error(`Couldn't start the ${suite} tests: ${result.error.message}`);
      status = 1;
      break;
    }
    if (result.status !== 0) {
      console.error(`\nThe ${suite} tests failed (exit code ${result.status}). Stopping here.`);
      status = result.status || 1;
      break;
    }
  }
} finally {
  rmSync(tempDir, { recursive: true, force: true });
}

if (status === 0) console.log(`\nAll tests passed: ${chosen.join(", ")}.`);
process.exit(status);
