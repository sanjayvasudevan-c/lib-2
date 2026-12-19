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

## Backend completion (19 Dec 2026)

- One source of truth: all app data is in `documents` (CmsStore/SqlStore); typed tables remain only for users, tokens and
  rate limits. Alembic `a1d2c3e4f5b6` drops the other typed tables. `data_routes.py` replaced by `me`, `catalog`,
  `lending`, `reviews`, `shelf_routes`, `cms_crud`. SqlStore locks every document it touches (also missing ones) and
  retries on conflicts. Routes: `backend/API.md`.
- CMS publish/rollback/schedule and `/v1/packs` use one Publisher and disk storage.
- Security: no default secrets outside dev; rate limits persist on failure, per-account login limit; account record
  (disabled/role) checked per request; tokens printed in dev only; no dev mock; permissions follow the old rules.
- Firebase and edition gating removed from the backend. `scripts/seed_local.py` loads the Excel register and demo data.

Tests removed (they covered removed mechanics only): `test_edition`, `test_firestore_pack_storage`, `test_first_load`,
`test_first_load_emulator`, `test_seed_emulator`, `test_set_admin_script`, `test_samples_steps` (topics-then-content kept in
`test_samples_content`), `test_api_postgres_permissions` (replaced by `test_api_permissions`); single tests: free-edition
news-source gate, admin_local loopback/emulator guards, importer/seed/tag emulator guards, admin_local route table and dev
legacy CRUD, Google OIDC internal auth (replaced by shared-secret tests), rules-template assertions in `test_lane_contract`,
role-claim unit tests of the removed `app/roles.py` (replaced by `test_roles` against the database).
Ported: `test_set_role_script` into `test_roles`; `test_free_edition_no_network` to `test_no_outbound_network`;
`*_emulator` tests to `test_db_tools` and `test_db_cms_e2e` (PostgreSQL); the emulator sample-loader test is covered by
running `seed_local.py` twice, not by a test.

Not done / known:
- `test_v9_golden::test_real_gates` cold-start budget (3 s) fails on this machine, as it did before the migration.
- Frontend, `firestore.rules*`, `functions/` and `infra/` were not touched.

Backend tests: 685 passed, 1 failed (the latency budget above), 2 skipped, against library_nav_test.

## Frontend port, cleanup and local run (19 Dec 2026)

- Every `firebase/*` use now goes through `apiClient` (token attach and refresh). Live listeners became polling: books,
  loans and requests every 15 s, Read Later every 60 s. Packs are read through `apiPackSource`.
- `EDITION`/`isFree`/`isFull`, the `firebase` packages and `config/firebase.ts` are gone; `npm ci` works again.
- Removed with the free edition: the on-device assistant engine (`features/assistant/local`), the on-device notices, stats,
  renewal and stage-suggestion code, `startIssue` in the Tech Weekly editor (the server draft job does it), and the
  console's on-device recompute buttons.
- Exported names were kept (`FirestoreBookRepository`, `FirestoreLendingRepository`, `firestoreManifestSource`); renaming
  them is an optional follow-up.
- Screen changes (existing styles reused): AuthScreen gained "Verify email" and "Forgot password?" with a token field and a
  notice box; Quick Test Accounts now lists the seeded accounts. Admin screens lost the "library computer" gating and note.
  ProfileScreen no longer reads loans after sign out.
- Deleted: `firebase*.json`, `firestore.rules.tmpl`, `firestore.indexes.json`, `storage.rules.tmpl`, `functions/`,
  `edition-manifest.json`, `scripts/build-rules.cjs`, `scripts/free-edition-audit.cjs`, `infra/`, `FUTURE.md`,
  `seed/fixtures/parity/`, `backend/scripts/export_parity_fixtures.py`, emulator and rules Jest configs. CI is
  `.github/workflows/library-app-ci.yml` with a PostgreSQL service (not yet run on GitHub).
- Deleted tests: `test_functions_domain.py`; frontend `buildRules`, `editionManifest`, `freeEditionAudit`, `edition`,
  `DeployedFreeApp`, `assistant/local` golden and parity, `assistantClientFree`, `deviceNotices`, `myLoans`, `noBillableCall`,
  `pushRuntimeFree`, `requestsFree`, `utils/{notices,renewal,stageSuggest,stats}`, `firestorePackSource` (replaced by
  `apiPackSource`), all `*.emulator.test.ts` and `tests/rules/`. The free-edition cases inside kept test files went too.
  The emulator and rules tests have no one-to-one replacement; server behaviour is covered by the backend tests.
- `scripts/dev.sh` sets up a fresh clone, uses port 8765 (`API_PORT`) on 127.0.0.1 and writes random secrets to
  `backend/.env`. Checked from a fresh clone with native PostgreSQL and with Docker (Docker is now available on this host).

Results: frontend `tsc --noEmit` clean, Jest 747 passed with `PACK_PYTHON` set (without it `realPack` is skipped); backend
675 passed, 1 failed (`test_v9_golden::test_real_gates` latency budget), 2 skipped.
