# Feature Inventory & Firestore Collection Map

> Historical: written before the migration off Firebase. Service and collection names below describe the old code.

Verified directly against `local-backend` (branched from `final-branch` at `6781393`).
This table is the test checklist for Step 9 (Playwright browser testing).

## Feature Inventory

| # | Feature | Roles | Screens | Services | Backend Routes | Firestore Collections (R/W) | Status |
|---|---|---|---|---|---|---|---|
| 1 | Auth (sign in, verify, sign out, reset, role routing) | all | `screens/AuthScreen.tsx`, `App.tsx` | `services/authService.ts`, `services/authPolicy.ts` | `GET /v1/me` (new: `/v1/auth/*`) | `users` (R/W own) | partial (`AuthScreen.tsx` has no sign-up UI path yet) |
| 2 | Role management (admin team) | admin | `features/admin/cms/TeamScreen.tsx` | `services/cms/*` | `POST /v1/admin/roles` | `users`, `auditLog` | works |
| 3 | 3D campus & library map | student | `screens/StudentMapScreen.tsx` | `components/map3d/`, `services/catalogRepository.ts` | pack endpoints | `packs`, `availability`, `shelves` | works |
| 4 | Explore & on-device search | student | `features/explore/SearchScreen.tsx` | `services/search/`, `minisearch` | pack endpoints | `packs` | partial (summaries for 116/4,223 titles) |
| 5 | Title info & live availability | student | `features/explore/TitleInfoScreen.tsx` | `services/contentRepository.ts`, `services/availabilityRepository.ts` | pack endpoints | `packs`, `availability` | partial (polling ~2 min, not push) |
| 6 | QR scan & borrow request | student | `screens/QRScannerScreen.*` | `services/lendingService.ts`, `services/firestoreAdapter.ts` | new lending routes | `books`, `borrowLocks`, `activeRequests`, `bookCustody` | works |
| 7 | QR generation & printable A4 labels | admin | `components/QRCodeModal.tsx`, `screens/AdminCatalogScreen.tsx` | `services/qrEngine.ts`, `services/labels/` | — | `books` | works |
| 8 | Admin catalog, approve/decline/return | admin | `screens/AdminCatalogScreen.tsx`, `screens/admin/*` | `hooks/useAdminCatalog.ts`, `services/firestoreAdapter.ts` | new lending/admin routes | `books`, `loans`, `activeRequests`, `borrowLocks`, `bookCustody`, `availability` | works |
| 9 | Loans & renewal (1 renewal, blocked if overdue/reserved) | student | `screens/CollectionsScreen.tsx` | `services/myLoans.ts`, `services/loanRenewal.ts` | `POST /v1/loans/{loan_id}/renew` | `loans`, `borrowLocks`, `config` | works (server route parked in `free`) |
| 10 | Notices (due-soon & overdue) | student | `features/notifications/NotificationsScreen.tsx` | `services/notificationRepository.ts`, `services/pushRuntime.ts` | `POST /internal/jobs/morning` | `notifications`, `loans`, `mailLog` | works (server reminders + push parked) |
| 11 | Read later | student | `screens/CollectionsScreen.tsx`, `screens/ProfileScreen.tsx` | `services/readLaterService.ts` | new route | `readLater` | works |
| 12 | Reviews (create, edit, delete, own list) | student, admin | `components/BookReviewModal.tsx`, `screens/ProfileScreen.tsx` | `services/reviewRepository.ts` | new route | `titles/{t}/reviews`, `votes`, `reports` | partial (moderation UI not built) |
| 13 | Dashboard (XP, level, streak, badges, leaderboard) | student | `features/dashboard/DashboardScreen.tsx` | `services/statsRepository.ts` | `POST /internal/jobs/nightly` | `userStats`, `leaderboards`, `users/{u}/private/activity` | partial (server leaderboard parked) |
| 14 | Shelf suggestion, placement & audit | admin | `features/admin/shelf/*` | `services/shelf/shelfService.ts`, `shelfRepository.ts`, `shelfAudit.ts` | `POST /v1/dev/jobs/*` | `shelves`, `books`, `reshelveTasks`, `placementRuns`, `shelfModel`, `locationEvents` | works |
| 15 | Catalog import (Excel register) | admin | `features/admin/cms/BulkImportScreen.tsx` | `services/cms/*` | `POST /v1/admin/import/register`, `POST /v1/admin/import/{type_}` | `titles`, `books`, `availability` | works |
| 16 | CMS content, approve, publish, schedule, rollback, settings | admin, editor, club_owner | `features/admin/cms/ContentListScreen.tsx`, `ContentEditorScreen.tsx`, `PacksScreen.tsx`, `SettingsScreen.tsx`, `TitleTopicsScreen.tsx` | `services/cms/cmsRepository.ts` | `/v1/admin/content/*`, `/v1/admin/packs/*`, `/v1/admin/settings`, `/v1/admin/loan-rules`, `/v1/admin/titles/{id}/topics` | `titleContent`, `topics`, `reels`, `roadmaps`, `weeklyIssues`, `clubs`, `posts`, `config`, `packs`, `meta`, `auditLog` | works |
| 17 | Club hub, articles, podcasts, events | student, club_owner, editor, admin | `features/hub/*` | `services/hubRepository.ts` | CMS + pack routes | `clubs`, `posts`, `packs` | works |
| 18 | Tech Weekly (issue & editor) | student, editor, admin | `features/weekly/TechWeeklyScreen.tsx`, `features/admin/cms/TechWeeklyEditor.tsx` | `services/weeklyRepository.ts` | `POST /v1/admin/tech-weekly/draft`, `POST /internal/jobs/weekly` | `weeklyIssues`, `packs` | works (draft job parked in `free`) |
| 19 | Reels & ambient sound | student, editor, admin | `features/reels/ReelsScreen.tsx` | `services/reels/reelsRepository.ts`, `activityRepository.ts`, `ambientSources.ts` | CMS + pack routes | `reels`, `ambientClips`, `config/ambient`, `users/{u}/private/activity`, `prefs` | partial (`GenerateFromBook.tsx` not mounted) |
| 20 | Roadmaps & custom stages | student, editor, admin | `features/roadmaps/RoadmapScreen.tsx` | `services/roadmapRepository.ts`, `services/roadmapAdminApi.ts` | `POST /v1/roadmaps/custom-stage`, `POST /v1/admin/roadmaps/recompute` | `roadmaps`, `users/{u}/private/roadmapProgress`, `availability` | works (server routes parked in `free`) |
| 21 | Book requests & voting + insights | student, admin | `features/requests/MyRequestsScreen.tsx` | `services/requestRepository.ts`, `services/requestsFree.ts` | `POST /v1/requests`, `GET /v1/requests/mine`, `POST /v1/requests/{id}/vote`, `POST /v1/admin/requests/{id}/status`, `POST /v1/insights/misses`, `GET /v1/admin/insights` | `bookRequests`, `voters`/`votes`, `requestVoters`, `requestOwners`, `insights`, `users/{u}/private/requests` | works (server routes parked in `free`) |
| 22 | Assistant (intent + BM25 + guard; optional MiniLM) | student, admin | `features/assistant/AssistantScreen.tsx` | `services/assistantClient.ts`, `features/assistant/local/` | `POST /v1/assistant/ask`, `GET /v1/admin/assistant/stats` | `usage`, `rateLimits`, `packs` | works (server API & stats parked in `free`) |
| 23 | Test console (dev only) | dev | `features/console/TestConsoleScreen.tsx` | `features/console/registry/` | `GET /v1/dev/health`, `POST /v1/dev/jobs/{name}`, `POST /v1/dev/samples/step/{name}`, `POST /v1/dev/samples/clear` | all (dev only) | works |

## Firestore Collections & Access Rules (from `firestore.rules.tmpl`)

| Collection | Key Fields / Purpose | Read | Write |
|---|---|---|---|
| `users/{u}` | `email`, `role` (`student` claim mirror), `name`, `department`, `pushTokens`, `notificationPrefs` | admin, self | create: self (`role=='student'`, matching email); update: admin or self whitelist; delete: deny |
| `users/{u}/private/{d}` | `prefs`, `activity`, `roadmapProgress`, `requests` | self | self (validated shape) |
| `books/{c}` | copy doc: `titleId`, `accNo`, `department`, `shelfId`, `loc`, `status`, `resourceType` | authed | admin; student return request (`borrowed` -> `return_pending` if holder in `bookCustody`) |
| `bookCustody/{c}` | `uid`, borrower identity | admin, holder | admin |
| `borrowLocks/{b}` | `studentUid`, `bookId`, lock timestamp | authed | create: self (non-reference); update/delete: admin |
| `activeRequests/{r}` | `studentUid`, `bookId`, `type` (`borrow`/`return`), `status` | admin, owner (get missing allowed) | create: self (`pending`); update/delete: admin |
| `loans/{l}` | `studentUid`, `bookId`, `titleId`, `status`, `dueAt`, `dueAtTs`, `renewals`, `updatedAt` | admin, owner | admin; owner: return_pending or 1 renewal (not overdue, no lock) |
| `notifications/{n}` | `uid`, `kind`, `title`, `body`, `readAt`, `createdAt` | owner | update `readAt` only: owner; create/delete: deny |
| `mailLog/{m}` | email delivery log | admin | deny (server only) |
| `readLater/{u}` | saved title IDs | self | self |
| `meta/{d}` | manifest, version metadata | authed | admin |
| `config/{d}` | `rules`, `ambient`, CMS settings | authed | admin |
| `availability/{d}` | per-title & per-department availability counts | authed | admin |
| `shelves/{s}` | shelf config & capacity | authed | admin |
| `titles/{t}` | title catalog record | admin (students read pack) | admin |
| `titles/{t}/reviews/{u}` | `uid`, `rating` (1–5), `comment`, `status`, `helpfulCount`, `reportCount` | visible, owner, or admin | owner create/update/delete; admin update `status` |
| `titles/{t}/reviews/{u}/votes/{v}` | helpful vote | authed | self (not own review) |
| `titles/{t}/reviews/{u}/reports/{r}` | review report | admin | create: self |
| `titleContent/{x}` | CMS JSON body, `status`, `version`, `updatedAt` | editor/admin | editor/admin (draft create, no status/version bump) |
| `topics/{x}` | CMS topic docs | editor/admin | editor/admin |
| `reels/{x}` | CMS reel cards | editor/admin | editor/admin |
| `roadmaps/{x}` | CMS roadmap docs | editor/admin | editor/admin |
| `weeklyIssues/{x}` | CMS Tech Weekly issues | editor/admin | editor/admin |
| `clubs/{x}` | club docs | editor/admin, owning `club_owner` | admin; `club_owner` profile fields only |
| `posts/{x}` | `kind`, `clubId`, `status`, `publishedAt`, `updatedAt` | editor/admin, owning `club_owner` | editor/admin, owning `club_owner` (same `clubId`) |
| `reshelveTasks/{x}` | `copyId`, `status`, `finalSlot`, `suggestion`, `createdAt`, `doneAt`, `doneBy` | admin | admin (no delete) |
| `placementRuns/{x}` | placement batch records | admin | admin (no delete) |
| `shelfModel/{x}` | learned placement model | admin | admin (no delete) |
| `locationEvents/{x}` | `copyId`, `titleId`, `actorUid`, `to`, `reason`, `at` | admin | admin create only (append-only) |
| `feedback/{x}` | `uid`, `reason` | admin | create: self |
| `bookRequests/{b}` | `title`, `normTitle`, `author`, `topic`, `roadmapStageRef`, `status`, `voteCount`, `adminNote`, `createdAt` | authed | create/vote (deduped); admin status/note |
| `bookRequests/{b}/voters/{u}` | vote receipt | self | create: self |
| `bookRequests/{b}/votes/{u}` | vote receipt (full mode) | self | self |
| `requestVoters/{x}` | server-only vote ledger | deny (server only) | deny (server only) |
| `requestOwners/{x}` | server-only requester ledger | deny (server only) | deny (server only) |
| `userRoadmaps/{u}/items/{r}` | legacy (dead since V8) | deny | deny |
| `userStats/{u}` | XP, level, streak, badges | self, admin | deny (server only) |
| `leaderboards/{p}` | monthly leaderboard period doc | authed | deny (server only) |
| `usage/{x}` | assistant usage stats | admin | deny (server only) |
| `rateLimits/{x}` | rate limit counters | admin | deny (server only) |
| `insights/{x}` | search-miss insights | admin | deny (server only) |
| `auditLog/{x}` | `actorUid`, `action`, `target`, `summary`, `at` | admin | deny (server only) |
| `packs/{id}` + `chunks/{c}` | compressed pack bytes (moving to `PACKS_DIR`) | authed | deny (server only) |
| `ambientClips/{id}` | CC0 audio loop bytes (moving to `PACKS_DIR`) | authed | deny (server only) |

## Frontend Files Importing `firebase/*` (to replace in Step 5)

1. `src/config/firebase.ts`
2. `src/services/authService.ts`
3. `src/services/availabilityRepository.ts`
4. `src/services/cms/cmsRepository.ts`
5. `src/services/firestoreAdapter.ts` (`runTransaction`, `onSnapshot`)
6. `src/services/loanRenewal.ts` (`runTransaction`)
7. `src/services/myLoans.ts`
8. `src/services/notificationRepository.ts`
9. `src/services/packs/firestorePackSource.ts`
10. `src/services/packs/manifest.ts`
11. `src/services/pushRuntime.ts`
12. `src/services/readLaterService.ts` (`onSnapshot`)
13. `src/services/reels/activityRepository.ts`
14. `src/services/reels/ambientSources.ts`
15. `src/services/reels/reelsRepository.ts`
16. `src/services/requestRepository.ts`
17. `src/services/requestsFree.ts` (`runTransaction`)
18. `src/services/reviewRepository.ts`
19. `src/services/roadmapAdminApi.ts`
20. `src/services/roadmapRepository.ts` (`runTransaction`)
21. `src/services/shelf/shelfAudit.ts`
22. `src/services/shelf/shelfRepository.ts` (`runTransaction`)
23. `src/services/shelf/shelfService.ts` (`runTransaction`)
24. `src/services/statsRepository.ts`
25. `src/utils/loanTime.ts`
(Plus `src/services/api.ts` which uses `onSnapshot`.)
