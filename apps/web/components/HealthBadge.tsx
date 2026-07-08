"use client";

import { useQuery } from "@tanstack/react-query";

import { healthQueryOptions } from "@/lib/queries";

export function HealthBadge() {
  const { data, isPending, isError } = useQuery(healthQueryOptions);

  let label: string;
  if (isPending) {
    label = "api: checking…";
  } else if (isError) {
    label = "api: unreachable";
  } else if (data.status === "ok") {
    label = "api: ok";
  } else {
    label = `api: ${data.status}`;
  }

  return (
    <p role="status" aria-live="polite" className="font-mono text-sm">
      {label}
    </p>
  );
}
