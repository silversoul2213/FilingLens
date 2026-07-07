"use client";

// TDD red-step stub: deliberately wrong so the co-located tests fail on
// ASSERTIONS (content), not on import. Replaced with the real TanStack Query +
// zod implementation in the following feat commit.
export function HealthBadge() {
  return (
    <p role="status" aria-live="polite" className="font-mono text-sm">
      api: unknown
    </p>
  );
}
