import { fireEvent, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, expect, it } from "vitest";

import HomePage from "@/app/page";
import { apiBaseUrl } from "@/lib/api";
import { server } from "@/test/msw/server";
import { renderWithClient } from "@/test/utils";

beforeEach(() => localStorage.clear());

const askUrl = `${apiBaseUrl()}/ask/stream`;
const meta = { model: "test-model", latency_ms: 120, input_tokens: 50, output_tokens: 12 };
const source = {
  chunk_id: "apple-1",
  accession: "0001193125-23-000106",
  cik: "0000320193",
  section_key: "item_7",
  chunk_index: 0,
  char_start: 12,
  char_end: 39,
  quote: "Total net sales were $383.3 billion.",
  ticker: "AAPL",
  form_type: "10-K",
  fiscal_year: 2023,
};

function ask() {
  renderWithClient(<HomePage />);
  fireEvent.change(screen.getByRole("textbox", { name: "Question" }), {
    target: { value: "What were Apple's total net sales in FY2023?" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Ask FilingLens" }));
}

function streamResult(result: object) {
  return new HttpResponse(`event: result\r\ndata: ${JSON.stringify(result)}\r\n\r\n`, {
    headers: { "content-type": "text/event-stream" },
  });
}

it("submits a question and lets the reader open the exact cited excerpt", async () => {
  let payload: unknown;
  server.use(
    http.post(askUrl, async ({ request }) => {
      payload = await request.json();
      return streamResult({
        status: "answered",
        answer: "Apple reported $383.3 billion.",
        claims: [{ text: "Apple reported $383.3 billion.", citation_indexes: [0], fact: null }],
        citations: [source],
        abstain_reason: null,
        meta,
      });
    }),
  );

  ask();

  expect(await screen.findByText("Apple reported $383.3 billion.")).toBeInTheDocument();
  expect(payload).toEqual({ question: "What were Apple's total net sales in FY2023?" });
  fireEvent.click(screen.getByRole("button", { name: "View source 1" }));
  expect(screen.getByText(source.quote)).toBeVisible();
  expect(screen.getByRole("link", { name: "Open SEC filing" })).toHaveAttribute(
    "href",
    "https://www.sec.gov/Archives/edgar/data/320193/000119312523000106/0001193125-23-000106-index.htm",
  );
});

it("displays abstention as an outcome", async () => {
  server.use(
    http.post(askUrl, () =>
      streamResult({
        status: "abstained",
        answer: null,
        claims: [],
        citations: [],
        abstain_reason: "no_supported_claims",
        meta,
      }),
    ),
  );

  ask();

  expect(await screen.findByRole("heading", { name: "Insufficient evidence" })).toBeVisible();
});

it("keeps the question and shows an error after a malformed response", async () => {
  server.use(http.post(askUrl, () => streamResult({ status: "answered" })));

  ask();

  expect(await screen.findByRole("alert")).toHaveTextContent("Could not complete the request");
  expect(screen.getByRole("textbox", { name: "Question" })).toHaveValue(
    "What were Apple's total net sales in FY2023?",
  );
});

it("restores a completed question and its filters without sending it again", async () => {
  let submissions = 0;
  server.use(
    http.post(askUrl, () => {
      submissions += 1;
      return streamResult({
        status: "abstained",
        answer: null,
        claims: [],
        citations: [],
        abstain_reason: "no_supported_claims",
        meta,
      });
    }),
  );
  const page = renderWithClient(<HomePage />);
  fireEvent.change(screen.getByRole("textbox", { name: "Question" }), {
    target: { value: "Find the cash flow statement" },
  });
  fireEvent.change(screen.getByRole("combobox", { name: "Company" }), {
    target: { value: "ORCL" },
  });
  fireEvent.change(screen.getByRole("spinbutton", { name: "Fiscal year" }), {
    target: { value: "2025" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Ask FilingLens" }));
  await screen.findByRole("heading", { name: "Insufficient evidence" });
  page.unmount();

  renderWithClient(<HomePage />);
  fireEvent.click(await screen.findByRole("button", { name: /Find the cash flow statement/ }));
  expect(screen.getByRole("textbox", { name: "Question" })).toHaveValue(
    "Find the cash flow statement",
  );
  expect(screen.getByRole("combobox", { name: "Company" })).toHaveValue("ORCL");
  expect(screen.getByRole("spinbutton", { name: "Fiscal year" })).toHaveValue(2025);
  expect(submissions).toBe(1);
  fireEvent.click(screen.getByRole("button", { name: "Clear history" }));
  expect(screen.queryByRole("region", { name: "Recent questions" })).toBeNull();
});
