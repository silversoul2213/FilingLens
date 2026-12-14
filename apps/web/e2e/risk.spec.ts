import { expect, test } from "@playwright/test";

test("compares annual risk disclosures and filters the changes", async ({ page }) => {
  await page.route(
    (url) => url.pathname === "/risk-factors" && url.searchParams.has("ticker"),
    async (route) => {
      expect(Object.fromEntries(new URL(route.request().url()).searchParams)).toEqual({
        ticker: "AAPL",
        base_year: "2024",
        current_year: "2025",
      });
      await route.fulfill({
        headers: { "access-control-allow-origin": "*" },
        json: {
          ticker: "AAPL",
          base_year: 2024,
          current_year: 2025,
          base_accession: "0000320193-24-000123",
          current_accession: "0000320193-25-000079",
          base_filing_url:
            "https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm",
          current_filing_url:
            "https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm",
          changes: [
            {
              kind: "changed",
              previous: { start: 0, end: 30, text: "Supply depends on two vendors." },
              current: { start: 0, end: 32, text: "Supply depends on three vendors." },
            },
            {
              kind: "added",
              previous: null,
              current: { start: 33, end: 71, text: "Supplier insurance costs have increased." },
            },
          ],
        },
      });
    },
  );

  await page.goto("/");
  await page.getByRole("link", { name: "Compare risk factors" }).click();
  await page.getByRole("button", { name: "Compare filings" }).click();
  const changes = page.getByRole("region", { name: "Risk factor changes" });
  await expect(changes).toContainText("Supply depends on two vendors.");
  await expect(changes).toContainText("Supply depends on three vendors.");
  await changes.getByRole("combobox", { name: "Change type" }).selectOption("added");
  await expect(changes).toContainText("Supplier insurance costs have increased.");
  await expect(changes).not.toContainText("Supply depends");
});
