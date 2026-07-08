import { expect, test } from "@playwright/test";

/**
 * The single `@live` smoke: a REAL browser against the REAL stack — no `page.route`,
 * no MSW. Playwright boots the API (uvicorn) and web (next dev) via the two
 * `webServer` entries the config adds when `E2E_LIVE=1`; a real Postgres must already
 * be up (see `make e2e-live`). This is the deferred live counterpart to the mocked
 * `health.spec.ts`, and the first exercise of the whole web → API → DB path — CORS
 * included (the browser fetches the API cross-origin, :3100 → :8000).
 *
 * Deselected from the default suite (`pnpm e2e` runs `--grep-invert @live`); run it
 * with `pnpm e2e:live` / `make e2e-live`, and in CI only on `main`.
 */
test("@live shows api: ok against the real API + Postgres", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("status")).toHaveText("api: ok", { timeout: 15_000 });
});
