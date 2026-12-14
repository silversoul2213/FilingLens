"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";

import { fetchRiskComparison, type RiskComparison } from "@/lib/api";
import { COMPANIES } from "@/lib/companies";

type RequestState =
  | { status: "idle" | "pending" }
  | { status: "error"; message: string }
  | { status: "complete"; comparison: RiskComparison };

const fieldClass = "rounded-lg border border-[#cbd3c8] bg-white px-3 py-2";
const kinds = { changed: "Changed", added: "Added", removed: "Removed" } as const;
type Kind = keyof typeof kinds;

export function RiskWorkspace() {
  const [ticker, setTicker] = useState("AAPL");
  const [baseYear, setBaseYear] = useState("2024");
  const [currentYear, setCurrentYear] = useState("2025");
  const [state, setState] = useState<RequestState>({ status: "idle" });
  const [filter, setFilter] = useState<Kind | "all">("all");
  const [limit, setLimit] = useState(20);
  const request = useRef<AbortController | null>(null);
  const pending = state.status === "pending";
  const invalidYears = Number(baseYear) >= Number(currentYear);

  useEffect(() => () => request.current?.abort(), []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (request.current || invalidYears) return;
    const controller = new AbortController();
    request.current = controller;
    setState({ status: "pending" });
    try {
      const comparison = await fetchRiskComparison(
        ticker,
        baseYear,
        currentYear,
        controller.signal,
      );
      if (!controller.signal.aborted) {
        setFilter("all");
        setLimit(20);
        setState({ status: "complete", comparison });
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        setState({
          status: "error",
          message: error instanceof Error ? error.message : "Could not compare the filings.",
        });
      }
    } finally {
      if (request.current === controller) request.current = null;
    }
  }

  const comparison = state.status === "complete" ? state.comparison : null;
  const changes =
    comparison?.changes.filter((change) => filter === "all" || change.kind === filter) ?? [];
  return (
    <>
      <form
        onSubmit={submit}
        className="mt-6 flex flex-wrap items-end gap-4 rounded-xl border border-[#dce0d6] bg-white p-5"
      >
        <label className="grid gap-1 text-sm font-medium">
          Company
          <select className={fieldClass} value={ticker} onChange={(e) => setTicker(e.target.value)}>
            {COMPANIES.map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label className="grid gap-1 text-sm font-medium">
          Base fiscal year
          <input
            className={`${fieldClass} w-28`}
            type="number"
            required
            min={1900}
            max={2100}
            value={baseYear}
            onChange={(e) => setBaseYear(e.target.value)}
          />
        </label>
        <label className="grid gap-1 text-sm font-medium">
          Current fiscal year
          <input
            className={`${fieldClass} w-28`}
            type="number"
            required
            min={1900}
            max={2100}
            value={currentYear}
            onChange={(e) => setCurrentYear(e.target.value)}
          />
        </label>
        <button
          type="submit"
          disabled={pending || invalidYears}
          className="rounded-lg bg-[#0c4e42] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
        >
          Compare filings
        </button>
        {invalidYears && <p className="w-full text-sm">Select an earlier base fiscal year.</p>}
      </form>
      {pending && (
        <p className="mt-5" role="status">
          Comparing risk disclosures…
        </p>
      )}
      {state.status === "error" && (
        <p className="mt-5 text-red-900" role="alert">
          {state.message}
        </p>
      )}
      {comparison && (
        <section className="mt-7" aria-label="Risk factor changes">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <h2 className="text-xl font-semibold">
              {comparison.ticker} · FY{comparison.base_year} to FY{comparison.current_year}
            </h2>
            <label className="grid gap-1 text-sm font-medium">
              Change type
              <select
                className={fieldClass}
                value={filter}
                onChange={(e) => {
                  setFilter(e.target.value as Kind | "all");
                  setLimit(20);
                }}
              >
                <option value="all">All changes</option>
                {Object.entries(kinds).map(([key, name]) => (
                  <option key={key} value={key}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="mb-5 mt-3 flex flex-wrap gap-4 text-sm">
            <a
              className="underline underline-offset-4"
              href={comparison.base_filing_url}
              target="_blank"
              rel="noreferrer"
            >
              Open FY{comparison.base_year} SEC filing
            </a>
            <a
              className="underline underline-offset-4"
              href={comparison.current_filing_url}
              target="_blank"
              rel="noreferrer"
            >
              Open FY{comparison.current_year} SEC filing
            </a>
          </div>
          {changes.length ? (
            <ul className="space-y-3">
              {changes.slice(0, limit).map((change) => (
                <li
                  key={`${change.kind}:${change.previous?.start}:${change.current?.start}`}
                  className="rounded-xl border border-[#dce0d6] bg-white p-5"
                >
                  <p className="mb-2 text-sm font-semibold text-[#075548]">{kinds[change.kind]}</p>
                  <div className="grid gap-4 sm:grid-cols-2">
                    {(
                      [
                        [comparison.base_year, change.previous],
                        [comparison.current_year, change.current],
                      ] as const
                    ).map(([year, passage]) => (
                      <div key={year} className="rounded-lg bg-[#f4f6ef] p-3">
                        <p className="mb-1 text-xs font-semibold text-[#496058]">FY{year}</p>
                        <p className="break-words text-sm leading-6">{passage?.text ?? "—"}</p>
                      </div>
                    ))}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p>No passages match this change type.</p>
          )}
          {changes.length > limit && (
            <button
              className="mt-4 rounded-lg border border-[#cbd3c8] bg-white px-4 py-2 text-sm font-semibold"
              type="button"
              onClick={() => setLimit(limit + 20)}
            >
              Show more changes
            </button>
          )}
        </section>
      )}
    </>
  );
}
