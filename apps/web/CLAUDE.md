# apps/web — Next.js frontend

App Router. Server components by default; `"use client"` only where interaction
demands it (the ask stream, citation panel, diff view).

## Conventions
- TypeScript strict; `any` and unchecked casts are review-blocking. Unknown data is
  `unknown` until zod-parsed.
- The API contract is generated: types come from `make api-types`
  (openapi-typescript). Never hand-write API types; if the contract changed,
  regenerate — a mismatch means the backend PR wasn't finished.
- Zod-parse every response at the boundary (including each SSE event) before it
  touches state. Render model output and filing text as plain text — no
  `dangerouslySetInnerHTML`, no markdown-to-HTML without sanitization.
- Server state via TanStack Query (keys centralized in `lib/queries.ts`); UI state
  via component state. No global stores until a real need is documented.
- Streaming: one typed SSE reader utility in `lib/sse.ts` with abort support;
  components consume an async iterator of parsed events, never raw fetch bodies.
- Styling: Tailwind; shared primitives in `components/ui`; co-locate
  `Component.test.tsx` with the component.
- Accessibility is a feature: Testing Library queries by role/label, keyboard
  navigation for citation chips and the source panel, visible focus states, axe
  clean in CI.
- Env: only `NEXT_PUBLIC_`-prefixed vars reach the client; the API base URL is the
  single such var. No secrets client-side, ever.
- States are designed, not defaulted: every data view implements loading, error,
  empty, and (for answers) abstained.

## Commands
- `pnpm --filter web test` — Vitest unit/component (MSW, offline)
- `pnpm --filter web e2e` — Playwright mocked suite; `e2e:live` for the single
  smoke against `make dev`
- `pnpm --filter web lint && pnpm --filter web typecheck`
