# Geo Tagging — working notes for contributors and AI assistants

Production system for Translumania (IVL asset registration & verification). Read `README.md` and
`docs/TECHNICAL_GUIDE.md` first; the plan is in `docs/PRODUCTION_PLAN.md` and `docs/TASKS.md`.

## How this project is worked on
- Development happens in **Claude Code inside VS Code** (the Claude Code extension), opened at the
  repository root on the owner's Mac. Run commands in VS Code's integrated terminal from the repo root.
- Follow the task order in `docs/TASKS.md`. Do one task (or a small group) at a time and finish it
  completely (code, tests, docs, progress board) before starting the next.

## Living context: `docs/WORKLOG.md` (mandatory)
- **Read `docs/WORKLOG.md` first**: at the start of every session and whenever earlier conversation
  has been summarised/compacted, before doing anything else. Its *Current state* section says where
  the work stands; its *Request log* records every request and every change.
- **Update it on every user message:** append an entry to the *Request log* (what was asked, what was
  done, files changed, results, open items) and keep *Current state* accurate. Never write secrets
  (passwords, tokens, tag URLs) into it.

## Rules
- **Never run `git commit` or `git push`.** The repository owner commits everything.
- Never use the name "TNSC". Project name: **Geo Tagging**. Client: **Translumania**.
- Production quality: no vulnerabilities, readable code, structured logging, latency-conscious.
- Every change keeps `make test` green: ruff format/lint, mypy --strict, pytest (coverage >= 90%),
  prettier, eslint (strict type-aware), tsc, vitest. Add tests for every behaviour change, and run
  the Playwright e2e suite for user-facing flows.
- API schema changes: run `make openapi` so `packages/api-client` stays in sync (CI checks drift).
- DB changes: new Alembic revision only (never edit applied migrations); `alembic check` must be clean.
- Every state-changing endpoint writes an audit entry via `app.modules.audit.service.record` in the same
  transaction, and logs a structured line (no secrets, no request bodies, no personal data).
- Errors: raise `AppError` subclasses with a stable `code`; never return raw exceptions.
- Frontend: all API calls go through `@geo/api-client` (typed); no tokens in localStorage.

## Progress board — update EVERY time a task changes state (mandatory)
Live board: https://claude.ai/artifact/3qhj2GC4yuJ9jQKZNXR48D  ·  Source of truth: `docs/progress-board.json`

When you start a task, finish it, or it gets blocked:
1. **Edit `docs/progress-board.json`:** set the task's `status` (`todo` | `in_progress` | `done` |
   `blocked`), write a one-line `note` (what was delivered and how it was verified, or what blocks it),
   set `updated_at` (YYYY-MM-DD) and `updated_by` ("Claude Code (VS Code)"), and update
   `current_sprint` when the sprint changes. Mark `done` only when all checks pass.
2. **Update `docs/progress.md`** (short narrative: what changed, verification, next step).
3. **Update the live board:**
   - If the `ArtifactData` tool is available: read `tasks/<task id>`, then `update` it with the new
     `status`/`note` (pass the version you read as `if_version`); also update `meta/board` with
     `updated_at`, `updated_by` and `current_sprint`. Batch several tasks into one `batch` call.
   - If it is not available: tell the owner, at the end of your reply, to open the board, select
     **Sync from repo file**, choose `docs/progress-board.json` and select **Apply to board**.
4. In your reply, state which board tasks you changed and their new status.

Adding a task: add it to `docs/TASKS.md` and to `docs/progress-board.json` with the next id in its
epic (e.g. `E4-7`), then sync the board the same way.

## Layout
services/api (FastAPI) · services/vision (internal) · apps/admin-web · apps/field-web ·
packages/{api-client,react-session,ui} · infra (compose, nginx, postgres init) · e2e (Playwright) ·
docs (guide, plan, tasks, progress, progress-board.json)
