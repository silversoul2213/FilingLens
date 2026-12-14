import Link from "next/link";

import { RiskWorkspace } from "@/components/RiskWorkspace";

export default function RiskFactorsPage() {
  return (
    <div className="min-h-screen bg-[#f4f6ef] text-[#172e26]">
      <header className="border-b border-[#dce0d6] bg-[#edf1e7]">
        <div className="mx-auto max-w-6xl px-5 py-4 sm:px-10">
          <Link href="/" className="text-lg font-bold tracking-tight">
            FilingLens
          </Link>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-5 pb-14 pt-10 sm:px-10 sm:pt-16">
        <h1 className="font-serif text-4xl tracking-tight sm:text-6xl">Compare risk factors</h1>
        <p className="mt-3 max-w-xl text-base leading-7 text-[#496058] sm:text-lg">
          Review changes to Item 1A across two annual filings from the same company.
        </p>
        <RiskWorkspace />
      </main>
    </div>
  );
}
