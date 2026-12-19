# Migration Log: Drop Firebase -> Local Backend (FastAPI + PostgreSQL) -> Vercel

Branch: `local-backend` (branched from `final-branch` at `6781393`)
Target remote: `lib2` (`https://github.com/sanjayvasudevan-c/lib-2.git`)

Note: Before branching, earlier uncommitted Blaze-plan changes (`docs/PLAN.md`, Cloud Functions WIP) were safely saved to git stash `blaze-plan-wip-backup (before off-Firebase migration)`.

## Environment

- Node: `v24.18.0`, npm available
- Python: `3.12.14` (venv at `library-app/backend/.venv`, managed with `uv`)
- PostgreSQL: `18.6` native (`postgres`, `initdb`, `pg_ctl`, `psql`) — Docker is not installed on this machine; `docker-compose.yml` will still be provided for Docker users.

## Step 1: Baseline (19 Dec 2026)

### Typecheck (`frontend`)
- `npx tsc --noEmit`: **PASS** (0 errors)

### Jest (`frontend`: `npx jest --ci --passWithNoTests --maxWorkers=2`)
- Test Suites: **111 passed, 4 failed, 2 skipped** (117 total)
- Tests: **1,283 passed, 4 failed, 27 skipped** (1,314 total)
- Snapshots: **9 passed** (9 total)
- Time: 78.7s
- Failures:
  1. `src/features/reels/__tests__/reelsScreen.test.tsx` — exceeded 5000 ms timeout
  2. `src/features/roadmaps/__tests__/roadmaps.test.tsx` — exceeded 5000 ms timeout
  3. `src/features/admin/cms/__tests__/TechWeeklyEditor.test.tsx` — `[free] start an issue by hand` (`saveDraft` assertion timed out / overlapping `act()`)
  4. `__tests__/freeEditionAudit.test.ts` — stale `functions/.pytest_cache/v/cache/nodeids` left from stashed Blaze WIP (subsequently deleted)

### pytest (`backend`: `.venv/bin/pytest -q`)
- **607 passed, 1 failed, 75 skipped** (683 total, 1 warning)
- Time: 170.27s
- Failure:
  1. `tests/test_v9_golden.py::test_real_gates` — cold-start latency `3.895s > 3.0s` budget (all accuracy/guard gates passed)
- Skipped: Firebase emulator tests (75)

### Emulators
- Not started; Firebase emulators are being replaced by local PostgreSQL + FastAPI.

## New Dependencies

- Backend (`requirements.txt`):
  - `sqlalchemy>=2.0.0` (2.1.10)
  - `alembic>=1.13.0` (1.20.1)
  - `psycopg[binary]>=3.2.0` (3.3.10)
  - `argon2-cffi>=23.1.0` (25.1.0)
  - `pyjwt>=2.9.0` (2.15.1, already present transitively)

## Screen-Level Changes

1. `frontend/src/screens/AuthScreen.tsx` — added minimal "Create account" / "Already have an account? Sign in" toggle + Full name field reusing existing pill input and button styles, wired to `AuthService.registerWithEmail`.
2. `frontend/src/features/admin/cms/ContentEditorScreen.tsx` — mounted existing `GenerateFromBook` component above `<ContentForm>` when `type === 'reel'`.

## Step 6: Parked Features Enabled Locally (19 Dec 2026)

All non-paid routers are now mounted unconditionally in `backend/main.py` (no `EDITION` gating):
- Server reminders & notifications (`POST /internal/jobs/morning`, `/v1/notifications`) — console/in-app notifier active by default when `BREVO_API_KEY` is unset.
- Nightly stats & monthly leaderboard (`POST /internal/jobs/nightly`, `/v1/stats/me`, `/v1/leaderboards/{period}`).
- Tech Weekly offline draft job (`POST /internal/jobs/weekly`, `/v1/admin/tech-weekly/draft`).
- Roadmaps custom-stage & recompute APIs (`/v1/roadmaps/custom-stage`, `/v1/admin/roadmaps/recompute`).
- Book requests, voting, admin status & search-miss insights (`/v1/requests`, `/v1/book-requests`, `/v1/insights/misses`, `/v1/admin/insights`).
- Server assistant API & usage stats (`/v1/assistant/ask`, `/v1/admin/assistant/stats`) — baseline BM25 + intent classifier active; MiniLM ONNX model stays optional/off unless weights exist.
- Auth & request rate limiters backed by PostgreSQL `rate_limits` table.
- Kept OFF (external/paid): Brevo email sending, Expo push/EAS, store fees, paid LLM adapters (`paid-llm-settings`, `paid-content-generation`).

## Decisions & Notes

- Earlier uncommitted Blaze-plan WIP stashed cleanly before branching off `final-branch` (`6781393`).
- Native PostgreSQL (`18.6`) is used locally because Docker is unavailable on this host; `library-app/docker-compose.yml` is still included for PostgreSQL 16.
