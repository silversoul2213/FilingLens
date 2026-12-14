"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { fetchSection, type Citation, type FilingSection } from "@/lib/api";

function filingUrl({ accession, cik: registrantCik }: Citation) {
  const cik = Number(registrantCik ?? accession.slice(0, 10));
  return `https://www.sec.gov/Archives/edgar/data/${cik}/${accession.replaceAll("-", "")}/${accession}-index.htm`;
}

function splitSection(section: FilingSection, citations: Citation[]) {
  // SEC offsets in Python count Unicode code points. JavaScript string indices count UTF-16.
  const characters = Array.from(section.text);
  const spans = citations.flatMap((citation, index) => {
    const { accession, section_key, char_start: start, char_end: end, quote } = citation;
    if (
      accession !== section.accession ||
      section_key !== section.section_key ||
      start >= end ||
      end > characters.length ||
      characters.slice(start, end).join("") !== quote
    ) {
      return [];
    }
    return [{ index, start, end }];
  });
  const points = [
    ...new Set([0, characters.length, ...spans.flatMap(({ start, end }) => [start, end])]),
  ];
  points.sort((first, second) => first - second);
  return {
    spans,
    parts: points.slice(0, -1).map((start, index) => ({
      start,
      text: characters.slice(start, points[index + 1]).join(""),
      citations: spans.filter((span) => span.start <= start && span.end > start),
    })),
  };
}

function SectionText({
  section,
  citations,
  sourceIndex,
  onSelect,
}: {
  section: FilingSection;
  citations: Citation[];
  sourceIndex: number;
  onSelect: (index: number) => void;
}) {
  const { parts, spans } = useMemo(() => splitSection(section, citations), [section, citations]);
  const active = useRef<HTMLElement>(null);
  const current = spans.find(({ index }) => index === sourceIndex);

  useEffect(() => {
    active.current?.scrollIntoView({ block: "nearest" });
  }, [sourceIndex, section]);

  return (
    <section className="mt-3" aria-label="Full filing section">
      <h4 className="text-sm font-semibold">{section.title}</h4>
      {spans.length > 1 && (
        <div className="my-2 flex flex-wrap gap-2" aria-label="Citations in this section">
          {spans.map(({ index }) => (
            <button
              className="rounded border border-[#b19459] px-2 py-1 text-xs aria-pressed:bg-[#0c4e42] aria-pressed:text-white"
              key={index}
              type="button"
              aria-pressed={index === sourceIndex}
              onClick={() => onSelect(index)}
            >
              Source {index + 1}
            </button>
          ))}
        </div>
      )}
      {!current && (
        <p className="mt-2 text-xs text-[#625437]">
          The selected excerpt could not be located at its indexed offset.
        </p>
      )}
      <div
        className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap break-words rounded border border-[#d7cdb9] bg-white p-3 text-sm leading-6"
        tabIndex={0}
      >
        {parts.map((part) => {
          if (!part.citations.length) return <span key={part.start}>{part.text}</span>;
          const selected = part.citations.some(({ index }) => index === sourceIndex);
          return (
            <mark
              key={part.start}
              ref={part.start === current?.start ? active : undefined}
              className={selected ? "bg-[#c7e1ca] text-inherit" : "bg-[#f4e2af] text-inherit"}
            >
              {part.text}
            </mark>
          );
        })}
      </div>
    </section>
  );
}

function FullSection({
  citations,
  index,
  onSelect,
}: {
  citations: Citation[];
  index: number;
  onSelect: (index: number) => void;
}) {
  const { accession, section_key: sectionKey } = citations[index];
  const [state, setState] = useState<FilingSection | "error" | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    fetchSection(accession, sectionKey, controller.signal)
      .then((section) => {
        if (!controller.signal.aborted) setState(section);
      })
      .catch(() => {
        if (!controller.signal.aborted) setState("error");
      });
    return () => controller.abort();
  }, [accession, sectionKey]);

  if (!state)
    return (
      <p className="mt-2 text-sm" role="status">
        Loading filing section…
      </p>
    );
  if (state === "error") {
    return (
      <p className="mt-2 text-sm" role="alert">
        Could not load the filing section.
      </p>
    );
  }
  return (
    <SectionText section={state} citations={citations} sourceIndex={index} onSelect={onSelect} />
  );
}

export function SourcePanel({
  citations,
  index,
  onSelect,
}: {
  citations: Citation[];
  index: number;
  onSelect: (index: number) => void;
}) {
  const source = citations[index];
  const [expanded, setExpanded] = useState(false);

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
      <div className="mt-4 flex flex-wrap gap-x-4 gap-y-2 text-sm font-semibold text-[#075548]">
        <button
          type="button"
          className="underline underline-offset-4"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? "Hide full section" : "Show full section"}
        </button>
        <a
          className="underline underline-offset-4"
          href={filingUrl(source)}
          target="_blank"
          rel="noreferrer"
        >
          Open SEC filing
        </a>
      </div>
      {expanded && (
        <FullSection
          key={`${source.accession}:${source.section_key}`}
          citations={citations}
          index={index}
          onSelect={onSelect}
        />
      )}
    </aside>
  );
}
