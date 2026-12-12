import { expect, test } from "@playwright/test";

test("opens XBRL evidence and the filing excerpt from a streamed answer", async ({ page }) => {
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
            citation_indexes: [0],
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
            accession: "0001045810-26-000021",
            cik: "0001045810",
            section_key: "item_15",
            chunk_index: 0,
            char_start: 0,
            char_end: 29,
            quote: "Revenue was $215,938 million.",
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
});
