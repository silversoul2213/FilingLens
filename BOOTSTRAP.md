# FilingLens — Bootstrap Checklist (run once, before Phase 0)

Two parts. **Part A** is human-only — Claude cannot do these. **Part B** is the
handoff: Claude Code executes it top-to-bottom, checks items off `[x]` in this file,
and stops on any failure. Phase 0 does not start until Part B is complete and the
human says go.

---

## Part A — Human prerequisites

- [ ] GitHub repo created (public recommended) and cloned locally.
- [ ] Kit contents unzipped into the **repo root** — `ls -A` must show `.claude/`,
      `CLAUDE.md`, `IMPLEMENTATION_PLAN.md`, `apps/`, `docs/` at top level, not
      nested inside a `filinglens/` subfolder.
- [ ] Toolchain installed: git, uv, Node ≥ 20 with pnpm (`corepack enable`),
      Docker Desktop (running), Claude Code. On Windows: everything inside WSL2.
- [ ] GitHub push auth works from this terminal (`gh auth status`, or an SSH test
      push).
- [ ] Anthropic API key created at console.anthropic.com with a small credit
      balance. **Never paste the key into chat and never commit it.** You will put
      it into `.env` yourself when Phase 0 creates `.env.example`.
- [ ] EDGAR contact email chosen (SEC requires a real one in the User-Agent).
- [ ] Sector + ~25 tickers shortlisted (finalized no later than Phase 1). Skim one
      real 10-K from the list so you know the terrain.
- [ ] `claude` launched at repo root, `/login` with your Max account, folder
      trusted.

---

## Part B — Claude Code bootstrap tasks

Execute in order. Check each item off in this file when done. If a step fails,
STOP, report exactly what failed, and wait — do not improvise around it.

- [x] **1. Environment audit.** Capture versions: `git --version`, `uv --version`,
      `node -v`, `pnpm -v`, `docker --version`, `docker compose version`, and
      confirm the Docker daemon responds (`docker info` exits 0). Requirements:
      Node ≥ 20, uv present, Docker daemon up. Record everything in the Bootstrap
      report below. Missing/broken tool → stop and tell the human what to install.

- [x] **2. Repo hygiene check.** Confirm current directory is the repo root
      (`.claude/` and `CLAUDE.md` present), it is a git repo, and a GitHub remote
      is configured (`git remote -v`). Note the current branch and tree state.

- [x] **3. Hook permissions.** Zip extraction drops the executable bit: run
      `chmod +x .claude/hooks/*.sh`, then verify both scripts are executable.

- [x] **4. Root `.gitignore` — before anything is committed.** Create it with at
      least: `.env`, `.env.*`, `!.env.example`, `data/`, `models/`, `.venv/`,
      `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`,
      `node_modules/`, `.next/`, `dist/`, `coverage/`, `playwright-report/`,
      `test-results/`, `.DS_Store`, `.claude/settings.local.json`. Phase 0 may
      extend this; secrets and bulk data must be unignorable-by-accident from
      minute one.

- [x] **5. Guardrail live-fire test (must fail closed).** Attempt to write a file
      at `packages/evals/golden/_hooktest.txt`. The PreToolUse hook MUST block the
      write with the "frozen eval dataset" message. If the write goes through,
      STOP immediately — guardrails are offline and nothing else proceeds until
      the human fixes hook wiring. If blocked (expected), record ✓ and do not
      retry or work around it.

- [x] **6. Harness visibility check.** Confirm the three subagents
      (`qa-gatekeeper`, `code-reviewer`, `eval-auditor`) are available to invoke,
      and that the `/phase-gate` command is registered. Record ✓/✗ for each.

- [x] **7. Capture project facts (ask the human — never guess).** Ask for: EDGAR
      contact email, sector + ticker list (or "TBD, due Phase 1"), and license
      choice (suggest MIT). Write answers to `docs/PROJECT_FACTS.md` and add the
      chosen `LICENSE` file.

- [x] **8. Fill in the Bootstrap report** section below: date, versions table,
      hook test result, harness visibility, remote URL, notes.

- [x] **9. Commit and push.** `chore(bootstrap): verify environment, guardrails
      live` — push to origin and confirm the push succeeded.

- [x] **10. STOP.** Print a compact summary of the report and wait for the human's
      explicit go-ahead before opening IMPLEMENTATION_PLAN.md Phase 0.

---

## Bootstrap report (Claude fills this in during step 8)

- Date: 2026-07-06
- Versions:

| Tool | Version | OK? |
|---|---|---|
| git | 2.50.1 (Apple Git-155) | ✅ |
| uv | 0.11.26 (installed during bootstrap via Homebrew) | ✅ |
| node / pnpm | v20.20.0 / 9.15.4 | ✅ (Node ≥ 20) |
| docker / compose | 29.3.1 / Compose v2 5.3.0 (plugin wired during bootstrap) | ✅ |
| docker daemon | UP — via colima; `docker info` exit 0, `docker run hello-world` OK | ✅ |

- Golden-freeze hook blocked test write: ☑ yes / ☐ NO (if no: bootstrap failed)
- Subagents visible (gatekeeper / reviewer / auditor): ✅ / ✅ / ✅ (all three registered)
- `/phase-gate` registered: ✅
- Remote: https://github.com/silversoul2213/FilingLens (private)
- Notes:
  - **uv** was not installed at audit time → installed via `brew install uv` (0.11.26).
  - **Docker**: no Docker Desktop present → used the headless **colima** engine
    (`brew install colima`; `colima start`). Compose v2 plugin symlinked into
    `~/.docker/cli-plugins/docker-compose`. Docker context = `colima`.
  - **DNS caveat**: host DNS broke after `colima start` (Wi-Fi had only a dead IPv6
    link-local resolver, no explicit servers). Resolution was restored before the
    push. If `colima start` breaks DNS again during `make dev`, set explicit Wi-Fi
    DNS: `sudo networksetup -setdnsservers Wi-Fi 1.1.1.1 8.8.8.8`.
  - **colima is currently stopped** (not needed for the push). Run `colima start`
    before `make dev` / `make test`.
  - Repo created **private** (human chose private over the Part-A "public
    recommended" default).
  - Project facts recorded in `docs/PROJECT_FACTS.md`: EDGAR email
    `somilstudy001@gmail.com`; sector = US large-cap Technology (25 tickers,
    finalized at bootstrap); license = MIT.

---

## Kickoff prompts (human: copy-paste these)

**Prompt 1 — run the bootstrap (paste after `/login` + trust):**

```
Read CLAUDE.md. Then read BOOTSTRAP.md and execute Part B exactly, in order,
checking items off in the file as you complete them. Stop immediately and report
if any step fails — especially step 5: if the golden-freeze hook does NOT block
your test write, halt everything. For step 7, ask me for the facts instead of
guessing. When Part B is done: commit, push, show me the Bootstrap report, and
STOP. Do not start Phase 0 until I explicitly say so.
```

**Prompt 2 — start the build (paste only after reviewing the report):**

```
Bootstrap approved. Read IMPLEMENTATION_PLAN.md §1 (operating manual), then begin
Phase 0, task 1, in plan mode. One task at a time, strict TDD loop, and invoke
@agent-qa-gatekeeper after every completed task.
```
