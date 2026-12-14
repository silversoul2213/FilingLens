import { z } from "zod";

import type { components } from "@/lib/openapi";
import { readEvents } from "@/lib/sse";

/**
 * Contract the web app REQUIRES of the API's `GET /health` (built in Phase 0
 * task 4). zod strips unknown keys, so a future `{status, db, ...}` payload stays
 * forward-compatible. Task 4's endpoint MUST satisfy this schema.
 */
export const HealthSchema = z.object({
  status: z.enum(["ok", "degraded", "error"]),
});
export type Health = z.infer<typeof HealthSchema>;

/** The single `NEXT_PUBLIC_`-prefixed client var: the API base URL. */
export function apiBaseUrl(): string {
  return process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
}

export async function fetchHealth(): Promise<Health> {
  const res = await fetch(`${apiBaseUrl()}/health`, {
    headers: { accept: "application/json" },
  });
  if (!res.ok) {
    throw new Error(`health request failed: ${res.status}`);
  }
  return HealthSchema.parse(await res.json());
}

const CitationSchema = z.object({
  chunk_id: z.string(),
  accession: z.string().regex(/^[0-9]{10}-[0-9]{2}-[0-9]{6}$/),
  section_key: z.string(),
  chunk_index: z.number().int().nonnegative(),
  char_start: z.number().int().nonnegative(),
  char_end: z.number().int().nonnegative(),
  quote: z.string(),
  ticker: z.string(),
  form_type: z.string(),
  fiscal_year: z.number().int(),
  cik: z
    .string()
    .regex(/^[0-9]{10}$/)
    .nullable(),
});
export type Citation = z.infer<typeof CitationSchema>;

const FilingFactSchema = z.object({
  taxonomy: z.string(),
  tag: z.string(),
  unit: z.string(),
  value: z.string(),
  period_end: z.iso.date(),
});

const AskMetaSchema = z.object({
  model: z.string().nullable(),
  latency_ms: z.number().int().nonnegative(),
  input_tokens: z.number().int().nonnegative().nullable(),
  output_tokens: z.number().int().nonnegative().nullable(),
  cost_usd: z
    .string()
    .regex(/^\d+(?:\.\d+)?$/)
    .nullish(),
});

const CalculationSchema = z.object({
  operation: z.enum(["value", "sum", "delta", "growth_pct", "ratio"]),
  value: z.string(),
  unit: z.string(),
  inputs: z.array(
    z.object({
      ticker: z.string(),
      fiscal_year: z.number().int(),
      accession: z.string(),
      metric: z.enum([
        "revenue",
        "net income",
        "operating income",
        "research and development expense",
        "total assets",
        "diluted earnings per share",
      ]),
      fiscal_period: z.enum(["FY", "Q1", "Q2", "Q3", "Q2_YTD", "Q3_YTD"]),
      taxonomy: z.string(),
      tag: z.string(),
      unit: z.string(),
      value: z.string(),
      period_start: z.iso.date().nullable(),
      period_end: z.iso.date(),
    }),
  ),
}) satisfies z.ZodType<components["schemas"]["CalculationResponse"]>;

const AskOutcomeSchema = z
  .discriminatedUnion("status", [
    z.object({
      status: z.literal("answered"),
      answer: z.string().min(1),
      claims: z
        .array(
          z.object({
            text: z.string().min(1),
            citation_indexes: z.array(z.number().int().nonnegative()).min(1),
            fact: FilingFactSchema.nullable(),
          }),
        )
        .min(1),
      citations: z.array(CitationSchema).min(1),
      abstain_reason: z.null(),
      calculation: CalculationSchema.nullish(),
      meta: AskMetaSchema,
    }),
    z.object({
      status: z.literal("abstained"),
      answer: z.null(),
      claims: z.tuple([]),
      citations: z.tuple([]),
      abstain_reason: z.enum([
        "no_chunks",
        "insufficient_evidence",
        "no_supported_claims",
        "verification_failed",
      ]),
      meta: AskMetaSchema,
    }),
  ])
  .refine(
    (outcome) =>
      outcome.status === "abstained" ||
      outcome.claims.every((claim) =>
        claim.citation_indexes.every((index) => index < outcome.citations.length),
      ),
    "A claim references a missing source",
  ) satisfies z.ZodType<components["schemas"]["AskResponse"]>;
export type AskOutcome = z.infer<typeof AskOutcomeSchema>;

export async function fetchAnswer(
  question: string,
  filters: Pick<components["schemas"]["AskFilters"], "ticker" | "fiscal_year">,
  signal: AbortSignal,
): Promise<AskOutcome> {
  const payload: components["schemas"]["AskRequest"] = {
    question,
    ...(Object.keys(filters).length ? { filters } : {}),
  };
  const response = await fetch(`${apiBaseUrl()}/ask/stream`, {
    method: "POST",
    headers: { accept: "text/event-stream", "content-type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });

  if (response.status === 503) throw new Error("The answer service is unavailable.");
  if (
    !response.ok ||
    !response.body ||
    !response.headers.get("content-type")?.startsWith("text/event-stream")
  ) {
    throw new Error("Could not complete the request.");
  }

  for await (const event of readEvents(response.body, signal)) {
    const payload: unknown = JSON.parse(event.data);
    if (event.event === "result") return AskOutcomeSchema.parse(payload);
    if (event.event === "error") {
      const error = z.object({ code: z.string() }).parse(payload);
      if (error.code === "answer_model_unavailable" || error.code === "upstream_model_error") {
        throw new Error("The answer service is unavailable.");
      }
      throw new Error("Could not complete the request.");
    }
  }

  throw new Error("Could not complete the request.");
}

const SectionSchema = z.object({
  accession: z.string(),
  section_key: z.string(),
  title: z.string(),
  text: z.string(),
}) satisfies z.ZodType<components["schemas"]["SectionResponse"]>;
export type FilingSection = z.infer<typeof SectionSchema>;

export async function fetchSection(
  accession: string,
  sectionKey: string,
  signal: AbortSignal,
): Promise<FilingSection> {
  const path = `/filings/${encodeURIComponent(accession)}/sections/${encodeURIComponent(sectionKey)}`;
  const response = await fetch(`${apiBaseUrl()}${path}`, { signal });
  if (!response.ok) throw new Error("Could not load the filing section.");
  const section = SectionSchema.parse(await response.json());
  if (section.accession !== accession || section.section_key !== sectionKey) {
    throw new Error("The filing section did not match the requested source.");
  }
  return section;
}

const RiskPassageSchema = z.object({
  text: z.string(),
  start: z.number().int().nonnegative(),
  end: z.number().int().nonnegative(),
});

const secUrl = z.url().refine((url) => new URL(url).origin === "https://www.sec.gov");
const RiskComparisonSchema = z.object({
  ticker: z.string(),
  base_year: z.number().int(),
  current_year: z.number().int(),
  base_accession: z.string(),
  current_accession: z.string(),
  base_filing_url: secUrl,
  current_filing_url: secUrl,
  changes: z.array(
    z.object({
      kind: z.enum(["added", "removed", "changed"]),
      previous: RiskPassageSchema.nullable(),
      current: RiskPassageSchema.nullable(),
    }),
  ),
}) satisfies z.ZodType<components["schemas"]["RiskComparison"]>;

export type RiskComparison = z.infer<typeof RiskComparisonSchema>;

export async function fetchRiskComparison(
  ticker: string,
  baseYear: string,
  currentYear: string,
  signal: AbortSignal,
): Promise<RiskComparison> {
  const query = new URLSearchParams({ ticker, base_year: baseYear, current_year: currentYear });
  const response = await fetch(`${apiBaseUrl()}/risk-factors?${query}`, { signal });
  if (response.status === 404) {
    throw new Error("Two annual risk-factor sections are required for this comparison.");
  }
  if (!response.ok) throw new Error("Could not compare the filings.");
  return RiskComparisonSchema.parse(await response.json());
}
