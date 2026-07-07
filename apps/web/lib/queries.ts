import { queryOptions } from "@tanstack/react-query";

import { fetchHealth } from "@/lib/api";

/** Centralized query keys (per apps/web/CLAUDE.md — keys live here, not inline). */
export const queryKeys = {
  health: ["health"] as const,
};

export const healthQueryOptions = queryOptions({
  queryKey: queryKeys.health,
  queryFn: fetchHealth,
});
