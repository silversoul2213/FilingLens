import { defineConfig, devices } from "@playwright/test";

/**
 * Mocked-backend is the DEFAULT suite (offline, CI-green): specs use `page.route`
 * to stub the API, so no real backend is needed. The single `@live` smoke against
 * the compose stack is deselected by default (`pnpm e2e` runs `--grep-invert @live`)
 * and lands in a later task once the real API `/health` exists.
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  reporter: "html",
  use: {
    baseURL: "http://localhost:3000",
    trace: "on-first-retry",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "pnpm dev",
    url: "http://localhost:3000",
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
