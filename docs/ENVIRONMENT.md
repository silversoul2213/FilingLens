# Local environment & gotchas

Durable notes a cold session (human or agent) needs **before** running Docker,
`make dev`, or `make test`. Human-supplied project inputs (EDGAR contact email,
ticker universe) live in `docs/PROJECT_FACTS.md`; this file is about the *dev
environment and toolchain*.

Detailed, subagent-facing review notes live under `.claude/agent-memory/` (tracked).
This file is the human-facing summary and the pointer to those.

---

## Docker runs via Colima (not Docker Desktop)

On the primary dev machine, Docker is provided by **Colima** (a headless Lima VM),
not Docker Desktop. This matters for `make dev` and integration tests (`make test`,
which needs the pgvector/langfuse compose stack).

- **Start Colima before anything that touches Docker:** `colima start` before
  `make dev` / `make test`. If containers can't be reached, check `colima status`
  and `docker ps` first.
- Compose v2 is the `docker compose` plugin, symlinked into
  `~/.docker/cli-plugins/docker-compose`; the active `docker context` is `colima`.
- Set up this way during the FilingLens bootstrap (2026-07-06) because Docker
  Desktop was not installed.

### Gotcha: `colima start` can knock out host DNS

**Symptom:** right after `colima start`, name resolution dies — `git push`, `brew`,
and EDGAR fetches fail with "could not resolve host".

**Cause:** Wi-Fi is left with only a dead IPv6 link-local resolver and no explicit
DNS servers.

**Diagnose:** `nslookup github.com` fails; `networksetup -getdnsservers Wi-Fi`
returns nothing / "There aren't any DNS Servers set".

**Fix (set explicit resolvers once):**

```sh
sudo networksetup -setdnsservers Wi-Fi 1.1.1.1 8.8.8.8
# revert to DHCP-provided DNS with:
sudo networksetup -setdnsservers Wi-Fi Empty
```

If the network breaks around `make dev`, check host DNS **before** debugging anything
else.

---

## Toolchain baselines

- **Python 3.12 via uv** (pinned in `.python-version`). `make setup` runs
  `uv python install 3.12` + `uv sync --all-packages --all-groups` +
  `uv run pre-commit install`.
- **Node ≥ 20 + pnpm via corepack** for the web workspace (lands in Phase 0 task 2;
  `make setup` skips the pnpm step until `apps/web/package.json` exists).
- **Pre-commit** runs the pinned local ruff (check + format) on Python files;
  the prettier hook is added with the web workspace.

---

## Web e2e runs on a dedicated port (3100)

Playwright's `webServer` (see `apps/web/playwright.config.ts`) boots Next on port
**3100**, deliberately decoupled from the human dev server's default **3000**.

- **Why:** the suite stays hermetic — it never reuses, nor is confused by, an
  unrelated app already occupying 3000. `reuseExistingServer` is `true` locally (so a
  warm 3100 dev server is reused) and `false` in CI (always a fresh boot).
- If you ever see the e2e suite hit the wrong app, check nothing else is bound to
  3100 and that `E2E_PORT` in the Playwright config still matches.

### The `@live` smoke: `make e2e-live` (real stack)

`pnpm e2e` (the default) is fully mocked and offline. The single `@live` smoke runs the
REAL stack — a browser at :3100 fetching the API at :8000, backed by Postgres:

- Run it with `make e2e-live` (or `pnpm --filter web e2e:live`). Preconditions: Docker
  reachable (Colima) and browsers installed once
  (`pnpm --filter web exec playwright install chromium`).
- `E2E_LIVE=1` is the switch: it makes `playwright.config.ts` add a SECOND `webServer`
  that boots `uvicorn` alongside `next dev`, so Playwright manages both processes.
  Without it, only `next dev` starts (the offline mocked suite).
- `make e2e-live` brings up the `db` service and blocks until it reports HEALTHY before
  the browser loads — the health badge fetches once (no client retry), so a half-ready
  DB would leave it stuck on a non-"ok" state.
- Cross-origin: the browser calls the API on a different port, so the API must send CORS
  headers (see the dev origins in `apps/api/src/api/main.py:create_app`). In CI this
  smoke runs on `main` only (see `.github/workflows/ci.yml`).

---

## Day-1 ingestion (Track A): EDGAR + the offset-frame seam

- **`EDGAR_USER_AGENT` is required for the live backfill.** `make backfill`
  (`python -m ingestion.backfill`) refuses to start while the User-Agent is the
  config placeholder — SEC 403-blocks generic/missing User-Agents. Set it in
  `.env` as `AppName contact@email` (the contact email is in `PROJECT_FACTS.md`):
  `EDGAR_USER_AGENT=FilingLens/0.1 somilstudy001@gmail.com`. All sec.gov traffic
  goes through `EdgarClient` (rate-limited; responses cached in `.edgar_cache/`,
  gitignored).
- **Run Alembic + backfill from the repo root** (`make migrate`, `make backfill`)
  so `Settings(env_file=".env")` resolves — `cd apps/api` would silently lose `.env`.
- **Offset-frame seam (Track A ↔ Track B merge):** `sections.char_start/char_end`
  are **filing**-relative; `Chunk.char_start/char_end` are **section**-relative —
  the merge-time chunk builder must translate. See `docs/CONTRACT_DAY1.md` §2 + §6.

---

## Known tooling footguns & parked decisions (Phase 0)

Durable record of Task-1 tooling decisions a future change could silently break.
Full detail is in the tracked subagent notes under `.claude/agent-memory/`.

- **`make test-api` masks only pytest exit 5** ("nothing collected"), never 1
  (failures) or 2 (collection error) — masking those would be silent-green. The two
  `find` patterns are hard-coded to pytest's *default* `python_files`; **revisit when
  real API tests land (Phase 0 task 4)**, and update the patterns if `python_files`
  is ever overridden in `pyproject.toml`. See
  `.claude/agent-memory/code-reviewer/reference-pytest-exit-codes.md`.
- **`asyncio_default_fixture_loop_scope` is pinned** (commit `d77a360`) to silence the
  pytest-asyncio default-loop-scope warning — a deliberate setting, **now set**, not a
  smell.
- **Test suites are strict-mypy-checked** via an auto-discovered second mypy run
  (commit `2353b9f`). Excluding tests from mypy was the original conscious choice; that
  exclusion is now **closed** — every `tests/` dir holding a `.py` file is picked up, so
  a new package's tests can't silently escape strict checking. Flag any future
  re-exclusion as a silent-green risk.
