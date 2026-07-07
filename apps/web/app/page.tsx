import { HealthBadge } from "@/components/HealthBadge";

export default function HomePage() {
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col gap-4 p-8">
      <h1 className="text-2xl font-semibold">FilingLens</h1>
      <HealthBadge />
    </main>
  );
}
