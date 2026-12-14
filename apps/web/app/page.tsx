import Link from "next/link";

import { AskWorkspace } from "@/components/AskWorkspace";
import { HealthBadge } from "@/components/HealthBadge";

export default function HomePage() {
  return (
    <div className="min-h-screen bg-[#f4f6ef] text-[#172e26]">
      <header className="border-b border-[#dce0d6] bg-[#edf1e7]">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-5 py-4 sm:px-10">
          <span className="text-lg font-bold tracking-tight">FilingLens</span>
          <div className="flex items-center gap-4">
            <Link
              href="/risk-factors"
              className="text-sm font-semibold text-[#075548] underline underline-offset-4"
            >
              Compare risk factors
            </Link>
            <HealthBadge />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-5 pb-14 pt-10 sm:px-10 sm:pt-16">
        <h1 className="font-serif text-4xl tracking-tight sm:text-6xl">Ask the filings</h1>
        <p className="mt-3 max-w-xl text-base leading-7 text-[#496058] sm:text-lg">
          Research SEC annual reports and open the filing excerpt behind each answer.
        </p>
        <AskWorkspace />
      </main>
    </div>
  );
}
