# Handoff (19 Dec 2026)

Repo `sanjayvasudevan-c/lib-2`, branch `local-backend`. App in `library-app/`.
Read `README-LOCAL.md`, `MIGRATION-LOG.md` and `backend/API.md` first.

## State
- Firebase is gone. FastAPI + PostgreSQL backend, Expo frontend. Start: `./library-app/scripts/dev.sh`.
- At handoff: `tsc` clean, Jest 755/755, pytest 685 passed, 2 skipped, 1 failed
  (`test_v9_golden::test_real_latency_gates`, assistant cold start about 4 s against a 3 s budget).
- Two Opus reviews were done and their findings given to a fix pass. The fixes are committed but not re-reviewed.

## Next task (asked for by the owner)
Make the frontend the one on `devmain` of https://github.com/Raghunath-Balaji/Library-CIT (public,
`ab9cc0c` at handoff), "as it is": same screens, components, styles and navigation.

- It branched from `main` (the MVP), still uses Firebase, and has none of the later features. Wire it to
  this backend; add no Firebase.
- Its Binder screen is our reels feed. Its Roadmaps screen is our roadmaps feature. Map Explore, map,
  collections, profile, QR and admin desk onto the matching services here.
- Keep every other feature (CMS, club hub, Tech Weekly, dashboard, notifications, book requests,
  assistant, shelf tools, sign-up, email verify, password reset) reachable through small entry points.
- Code with Sonnet, review with Opus.

## Still open after that
- Browser (Playwright) tests of every role and feature, with screenshots. None are committed, and the admin,
  CMS, verify and reset screens have not been clicked through.
- Security tool runs (npm audit, pip-audit, bandit, gitleaks) and `library-app/report/`.
- The CI workflow has never run. Android and iOS are untried.
- Vercel deploy: ask the owner first (database, backend host, pack files, scheduled jobs, email).
- Never push to `main` or `final-branch`, never force-push.
