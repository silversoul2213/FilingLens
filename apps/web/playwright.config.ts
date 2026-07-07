import { defineConfig, devices } from "@playwright/test";

/**
 * Mocked-backend is the DEFAULT suite (offline, CI-green): specs use `page.route`
 * to stub the API, so no real backend is needed. The single `@live` smoke against
 * the compose stack is deselected by default (`pnpm e2e` runs `--grep-invert @live`)
 * and lands in a later task once the real API `/health` exists.
 *
 * The e2e webServer runs on a DEDICATED port (3100), decoupled from the human dev
 * server's default 3000. This keeps the suite hermetic — it never reuses (or is
 * confused by) an unrelated app already occupying 3000.
 */
const E2E_PORT = 3100;
const E2E_BASE_URL = `http://localhost:${E2E_PORT}`;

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
  webServer: {
    command: `pnpm exec next dev --port ${E2E_PORT}`,
    url: E2E_BASE_URL,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
