"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";

import { fetchAnswer, type AskOutcome, type Citation } from "@/lib/api";

const EXAMPLES = [
  {
    label: "Apple net sales",
    ticker: "AAPL",
    year: "2023",
    question: "What were Apple's total net sales in fiscal year 2023?",
  },
  {
    label: "NVIDIA revenue",
    ticker: "NVDA",
    year: "2026",
    question: "What was NVIDIA's total revenue in fiscal year 2026?",
  },
];

type RequestState =
  | { status: "idle" | "pending" }
  | { status: "complete"; outcome: AskOutcome; question: string }
  | { status: "error"; message: string };

const abstentionMessages = {
  no_chunks: "No filing excerpts matched your question and filters.",
  insufficient_evidence:
    "The retrieved filings did not provide enough evidence to answer this question.",
  no_supported_claims: "No answer could be tied to the retrieved filing excerpts.",
  verification_failed: "The proposed answer could not be verified against the filing evidence.",
};

function filingUrl({ accession, cik: registrantCik }: Citation) {
  const cik = Number(registrantCik ?? accession.slice(0, 10));
  return `https://www.sec.gov/Archives/edgar/data/${cik}/${accession.replaceAll("-", "")}/${accession}-index.htm`;
}

function SourcePanel({ source, index }: { source: Citation; index: number }) {
  return (
    <aside
      className="rounded-xl border border-[#d7cdb9] bg-[#fcf9f0] p-5"
      id="filing-source"
      aria-label="Filing excerpt"
    >
      <p className="text-xs font-semibold uppercase tracking-wider text-[#625437]">
        Source {index + 1}
      </p>
      <h3 className="mt-2 text-lg font-semibold">
        {source.ticker} · {source.form_type} · FY{source.fiscal_year}
      </h3>
      <p className="mb-4 mt-1 text-sm text-[#625437]">
        {source.section_key.replaceAll("_", " ")} · {source.accession}
      </p>
      <blockquote
        className="max-h-80 overflow-auto whitespace-pre-wrap break-words border-l-2 border-[#b19459] pl-3 text-sm leading-6"
        tabIndex={0}
      >
        {source.quote}
      </blockquote>
      <a
        className="mt-4 inline-block text-sm font-semibold text-[#075548] underline underline-offset-4"
        href={filingUrl(source)}
        target="_blank"
        rel="noreferrer"
      >
        Open SEC filing
      </a>
    </aside>
  );
}

export function AskWorkspace() {
  const [question, setQuestion] = useState("");
  const [ticker, setTicker] = useState("");
  const [year, setYear] = useState("");
  const [state, setState] = useState<RequestState>({ status: "idle" });
  const [sourceIndex, setSourceIndex] = useState<number | null>(null);
  const request = useRef<AbortController | null>(null);
  const questionField = useRef<HTMLTextAreaElement>(null);
  const pending = state.status === "pending";

  useEffect(() => () => request.current?.abort(), []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const submitted = question.trim();
    if (submitted.length < 3 || request.current) return;

    const controller = new AbortController();
    request.current = controller;
    setSourceIndex(null);
    setState({ status: "pending" });

    try {
      const outcome = await fetchAnswer(
        submitted,
        { ...(ticker ? { ticker } : {}), ...(year ? { fiscal_year: Number(year) } : {}) },
        controller.signal,
      );
      if (!controller.signal.aborted)
        setState({ status: "complete", outcome, question: submitted });
    } catch (error) {
      if (!controller.signal.aborted) {
        const message =
          error instanceof Error && error.message === "The answer service is unavailable."
            ? error.message
            : "Could not complete the request. Try again.";
        setState({ status: "error", message });
      }
    } finally {
      if (request.current === controller) request.current = null;
    }
  }

  function cancel() {
    request.current?.abort();
    request.current = null;
    setState({ status: "idle" });
  }

  return (
    <div className="mt-8">
      <form
        onSubmit={submit}
        className="rounded-2xl border border-[#dce0d6] bg-white p-5 shadow-sm sm:p-7"
      >
        <label htmlFor="question" className="font-semibold">
          Question
        </label>
        <textarea
          ref={questionField}
          id="question"
          name="question"
          rows={3}
          required
          maxLength={2000}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="What did the company report?"
          className="mt-2 w-full resize-y rounded-lg border border-[#cbd3c8] bg-[#f8faf7] p-3 text-base"
        />
        <div className="mt-4 flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm font-medium">
            Company
            <select
              value={ticker}
              onChange={(event) => setTicker(event.target.value)}
              className="rounded-lg border border-[#cbd3c8] bg-white px-3 py-2"
            >
              <option value="">All companies</option>
              <option value="AAPL">Apple</option>
              <option value="MSFT">Microsoft</option>
              <option value="NVDA">NVIDIA</option>
              <option value="GOOGL">Alphabet</option>
              <option value="META">Meta</option>
            </select>
          </label>
          <label className="grid gap-1 text-sm font-medium">
            Fiscal year
            <input
              type="number"
              min={1900}
              max={2100}
              placeholder="Any year"
              value={year}
              onChange={(event) => setYear(event.target.value)}
              className="w-28 rounded-lg border border-[#cbd3c8] px-3 py-2"
            />
          </label>
          {pending ? (
            <button
              type="button"
              onClick={cancel}
              className="rounded-lg border border-[#cbd3c8] px-4 py-2 text-sm font-semibold sm:ml-auto"
            >
              Cancel
            </button>
          ) : (
            <button
              type="submit"
              disabled={question.trim().length < 3}
              className="rounded-lg bg-[#0c4e42] px-4 py-2 text-sm font-semibold text-white hover:bg-[#146151] disabled:opacity-50 sm:ml-auto"
            >
              Ask FilingLens
            </button>
          )}
        </div>
        <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-[#e4e8df] pt-4">
          <span className="mr-1 text-sm text-[#496058]">Examples</span>
          {EXAMPLES.map((example) => (
            <button
              key={example.ticker}
              type="button"
              className="rounded-full bg-[#ecf2ed] px-3 py-1.5 text-sm font-medium text-[#17483b] hover:bg-[#dae9de]"
              onClick={() => {
                setQuestion(example.question);
                setTicker(example.ticker);
                setYear(example.year);
                questionField.current?.focus();
              }}
            >
              {example.label} · FY{example.year}
            </button>
          ))}
        </div>
      </form>
      <div className="mt-6" aria-live="polite">
        {pending && (
          <p className="rounded-xl border border-[#dce0d6] bg-white p-5">
            Reviewing filing evidence…
          </p>
        )}
        {state.status === "error" && (
          <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-5 text-red-900">
            {state.message}
          </p>
        )}
        {state.status === "complete" && (
          <div className="grid items-start gap-4 lg:grid-cols-[1.35fr_1fr]">
            <section
              className="rounded-xl border border-[#dce0d6] bg-white p-5 sm:p-6"
              aria-label="Answer"
            >
              <h2 className="text-xl font-semibold">
                {state.outcome.status === "answered" ? "Answer" : "Insufficient evidence"}
              </h2>
              <p className="mb-4 mt-2 text-sm text-[#496058]">{state.question}</p>
              {state.outcome.status === "abstained" ? (
                <p>{abstentionMessages[state.outcome.abstain_reason]}</p>
              ) : (
                <ul className="space-y-3">
                  {state.outcome.claims.map((claim, index) => (
                    <li key={index} className="leading-7">
                      {claim.text}{" "}
                      {[...new Set(claim.citation_indexes)].map((citationIndex) => (
                        <button
                          key={citationIndex}
                          type="button"
                          aria-label={`View source ${citationIndex + 1}`}
                          aria-pressed={sourceIndex === citationIndex}
                          aria-controls={
                            sourceIndex === citationIndex ? "filing-source" : undefined
                          }
                          onClick={() =>
                            setSourceIndex(sourceIndex === citationIndex ? null : citationIndex)
                          }
                          className="mx-1 inline-flex size-7 items-center justify-center rounded-full border border-[#a9c9b7] bg-[#ecf2ed] text-xs font-semibold text-[#0c4e42] aria-pressed:border-[#0c4e42] aria-pressed:bg-[#0c4e42] aria-pressed:text-white"
                        >
                          {citationIndex + 1}
                        </button>
                      ))}
                      {claim.fact && (
                        <p className="mt-1 break-words text-xs leading-5 text-[#496058]">
                          XBRL · {claim.fact.taxonomy}:{claim.fact.tag} · {claim.fact.value}{" "}
                          {claim.fact.unit} · {claim.fact.period_end}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              <p className="mt-5 border-t border-[#e4e8df] pt-3 text-xs text-[#496058]">
                {(state.outcome.meta.latency_ms / 1000).toFixed(2)} s
                {state.outcome.meta.model ? ` · ${state.outcome.meta.model}` : ""}
                {state.outcome.meta.input_tokens !== null &&
                state.outcome.meta.output_tokens !== null
                  ? ` · ${state.outcome.meta.input_tokens + state.outcome.meta.output_tokens} tokens`
                  : ""}
                {state.outcome.meta.cost_usd && state.outcome.meta.model
                  ? ` · $${state.outcome.meta.cost_usd} estimated`
                  : ""}
              </p>
            </section>
            {sourceIndex !== null && state.outcome.status === "answered" && (
              <SourcePanel source={state.outcome.citations[sourceIndex]} index={sourceIndex} />
            )}
          </div>
        )}
      </div>
    </div>
  );
}
