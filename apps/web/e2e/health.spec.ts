import { expect, test } from "@playwright/test";

// Mocked-backend smoke (offline, CI-green): stub the API with page.route (NOT MSW).
// The single @live smoke against the real compose stack lands in a later task once
// the API's GET /health exists.
test("shows api: ok when the health endpoint is healthy", async ({ page }) => {
  await page.route("**/health", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ status: "ok" }),
    }),
  );

  await page.goto("/");

  await expect(page.getByRole("status")).toHaveText("api: ok");
});
