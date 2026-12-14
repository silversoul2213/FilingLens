import { expect, test } from "@playwright/test";

test("opens XBRL evidence and the filing excerpt from a streamed answer", async ({ page }) => {
  const prefix = "📄 Consolidated statements. ";
  const revenueQuote = "Revenue was $215,938 million.";
  const otherQuote = "See the statement of income.";
  const sectionText = `${prefix}${revenueQuote} ${otherQuote}`;
  const offset = Array.from(prefix).length;
  const accession = "0001045810-26-000021";
  await page.route(`**/filings/${accession}/sections/item_15`, async (route) => {
    await route.fulfill({
      headers: { "access-control-allow-origin": "*" },
      json: {
        accession,
        section_key: "item_15",
        title: "Financial statements",
        text: sectionText,
      },
    });
  });
  await page.route("**/ask/stream", async (route) => {
    const headers = {
      "access-control-allow-origin": "*",
      "access-control-allow-headers": "content-type",
      "access-control-allow-methods": "POST",
    };
    if (route.request().method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers });
      return;
    }

    expect(route.request().postDataJSON()).toEqual({
      question: "What was NVIDIA's total revenue in fiscal year 2026?",
      filters: { ticker: "NVDA", fiscal_year: 2026 },
    });

    await route.fulfill({
      status: 200,
      contentType: "text/event-stream",
      headers,
      body: `: heartbeat\n\nevent: result\ndata: ${JSON.stringify({
        status: "answered",
        answer: "NVDA revenue in FY2026 was $215,938 million.",
        claims: [
          {
            text: "NVDA revenue in FY2026 was $215,938 million.",
            citation_indexes: [0, 1],
            fact: {
              taxonomy: "us-gaap",
              tag: "Revenues",
              unit: "USD",
              value: "215938000000",
              period_end: "2026-01-25",
            },
          },
        ],
        citations: [
          {
            chunk_id: "nvda-item-15",
            accession,
            cik: "0001045810",
            section_key: "item_15",
            chunk_index: 0,
            char_start: offset,
            char_end: offset + revenueQuote.length,
            quote: revenueQuote,
            ticker: "NVDA",
            form_type: "10-K",
            fiscal_year: 2026,
          },
          {
            chunk_id: "nvda-item-15-1",
            accession,
            cik: "0001045810",
            section_key: "item_15",
            chunk_index: 1,
            char_start: offset + revenueQuote.length + 1,
            char_end: Array.from(sectionText).length,
            quote: otherQuote,
            ticker: "NVDA",
            form_type: "10-K",
            fiscal_year: 2026,
          },
        ],
        abstain_reason: null,
        meta: { model: "fixture", latency_ms: 18, input_tokens: 24, output_tokens: 7 },
      })}\n\n`,
    });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "NVIDIA revenue · FY2026" }).click();
  await page.getByRole("button", { name: "Ask FilingLens" }).click();

  await expect(page.getByRole("region", { name: "Answer" })).toContainText("215938000000 USD");
  await page.getByRole("button", { name: "View source 1" }).click();
  await expect(page.getByRole("complementary", { name: "Filing excerpt" })).toContainText(
    "Revenue was $215,938 million.",
  );
  await expect(page.getByRole("link", { name: "Open SEC filing" })).toHaveAttribute(
    "href",
    /www\.sec\.gov\/Archives\/edgar\/data\/1045810\//,
  );
  await page.getByRole("button", { name: "Show full section" }).click();
  const section = page.getByRole("region", { name: "Full filing section" });
  await expect(section).toContainText(sectionText);
  await expect(section.locator("mark")).toHaveText([revenueQuote, otherQuote]);
  await section.getByRole("button", { name: "Source 2" }).click();
  await expect(page.getByRole("button", { name: "View source 2" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});
