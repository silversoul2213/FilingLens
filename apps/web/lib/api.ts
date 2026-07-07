import { z } from "zod";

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
