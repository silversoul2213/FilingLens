import { http, HttpResponse } from "msw";

import { apiBaseUrl } from "@/lib/api";

/** Default happy-path handler; individual tests override via `server.use(...)`. */
export const handlers = [
  http.get(`${apiBaseUrl()}/health`, () => HttpResponse.json({ status: "ok" })),
];
