import { screen, waitFor } from "@testing-library/react";
import { delay, http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { apiBaseUrl } from "@/lib/api";
import { HealthBadge } from "@/components/HealthBadge";
import { server } from "@/test/msw/server";
import { renderWithClient } from "@/test/utils";

// Expected labels are stated here independently of the implementation (anti-gaming:
// never asserted from copied output). The badge exposes state via role="status".
const healthUrl = `${apiBaseUrl()}/health`;

describe("HealthBadge", () => {
  it("shows a checking state while the health request is pending", () => {
    server.use(
      http.get(healthUrl, async () => {
        await delay("infinite");
        return HttpResponse.json({ status: "ok" });
      }),
    );

    renderWithClient(<HealthBadge />);

    expect(screen.getByRole("status")).toHaveTextContent("api: checking…");
  });

  it('shows "api: ok" when the API reports healthy', async () => {
    server.use(http.get(healthUrl, () => HttpResponse.json({ status: "ok" })));

    renderWithClient(<HealthBadge />);

    expect(await screen.findByText("api: ok")).toBeInTheDocument();
  });

  it('shows "api: unreachable" when the API returns 500', async () => {
    server.use(http.get(healthUrl, () => new HttpResponse(null, { status: 500 })));

    renderWithClient(<HealthBadge />);

    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("api: unreachable"));
  });

  it('shows "api: unreachable" when the network request fails', async () => {
    server.use(http.get(healthUrl, () => HttpResponse.error()));

    renderWithClient(<HealthBadge />);

    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("api: unreachable"));
  });

  it('surfaces a non-ok status verbatim ("api: degraded")', async () => {
    // A 200 with status !== "ok" (e.g. DB down) is a valid contract response and
    // must render as-is, not as "unreachable".
    server.use(http.get(healthUrl, () => HttpResponse.json({ status: "degraded" })));

    renderWithClient(<HealthBadge />);

    expect(await screen.findByText("api: degraded")).toBeInTheDocument();
  });

  it('shows "api: unreachable" when the payload violates the schema', async () => {
    // 200 but an unknown status → HealthSchema.parse throws at the boundary → the
    // query errors → the unreachable branch (never trust an out-of-contract body).
    server.use(http.get(healthUrl, () => HttpResponse.json({ status: "weird" })));

    renderWithClient(<HealthBadge />);

    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("api: unreachable"));
  });
});
