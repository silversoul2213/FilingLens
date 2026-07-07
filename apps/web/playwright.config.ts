import { fileURLToPath } from "node:url";

import { defineConfig, devices } from "@playwright/test";

/**
 * Mocked-backend is the DEFAULT suite (offline, CI-green): specs use `page.route`
 * to stub the API, so no real backend is needed. The single `@live` smoke against
 * the real stack is deselected by default (`pnpm e2e` runs `--grep-invert @live`)
 * and run via `pnpm e2e:live` / `make e2e-live` (and in CI only on `main`).
 *
 * The e2e webServer runs on a DEDICATED port (3100), decoupled from the human dev
 * server's default 3000. This keeps the suite hermetic — it never reuses (or is
 * confused by) an unrelated app already occupying 3000.
 *
 * `webServer` is an ARRAY that grows a second entry only when `E2E_LIVE=1`: Playwright
 * then also boots the API (uvicorn) so the `@live` smoke has a real backend. The
 * mocked suite leaves `E2E_LIVE` unset and starts ONLY next-dev — no Python, fully
 * offline. Both subprocesses inherit `process.env`, so `DATABASE_URL` /
 * `NEXT_PUBLIC_API_BASE_URL` flow in from the caller (`make e2e-live` / the CI job).
 */
const E2E_PORT = 3100;
const E2E_BASE_URL = `http://localhost:${E2E_PORT}`;
const LIVE = !!process.env.E2E_LIVE;
// Repo root, resolved ESM-safe (no __dirname): this config lives at apps/web/.
const REPO_ROOT = fileURLToPath(new URL("../..", import.meta.url));

const webServer = {
  command: `pnpm exec next dev --port ${E2E_PORT}`,
  url: E2E_BASE_URL,
  reuseExistingServer: !process.env.CI,
  timeout: 120_000,
};

// `--no-sync`: the env is already synced by the caller, so a Playwright-spawned `uv`
// must not try to re-sync. `/health` is total (200 even if the DB is down), so DB
// readiness is guaranteed by the caller (compose healthcheck), not this url probe.
const apiServer = {
  command: "uv run --no-sync uvicorn --factory api.main:create_app --port 8000",
  cwd: REPO_ROOT,
  url: "http://localhost:8000/health",
  reuseExistingServer: !process.env.CI,
  timeout: 120_000,
};

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  reporter: "html",
  use: {
    baseURL: E2E_BASE_URL,
    trace: "on-first-retry",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: LIVE ? [apiServer, webServer] : webServer,
});
