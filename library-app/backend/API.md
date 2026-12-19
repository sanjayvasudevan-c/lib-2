# Backend API

Base URL locally: `http://127.0.0.1:<port>`. All `/v1` routes need `Authorization: Bearer <accessToken>` except the
`/v1/auth` routes that issue or consume tokens. Errors are `{"detail": "<code>"}` (422 validation errors are FastAPI's list).
Request bodies over 16 MB are refused (413 `request_too_large`); a private document over 256 KB is 413 `document_too_large`.
Timestamps are ISO 8601 strings. Documents come back in the same field names the app stored in Firestore.

Roles: `student`, `admin`, `editor`, `club_owner` (with `clubId`). The role and disabled flag are read from the
database on every request, so a change applies to tokens already issued.

## Changes the frontend must make

- `/api/books` and `/api/layout` no longer exist. The shelf layout is the bundled asset.
- Renewal is only `POST /v1/loans/{loanId}/renew`. Book requests are only `/v1/requests`.
- Packs: `GET /v1/packs/manifest` returns `{packs: {name: {v, url, sha256, bytes, rows, publishedAt}}, configV?}`;
  `url` is a path on this server (`/v1/packs/{name}?v=N`). The body is gzip with `Content-Encoding: gzip`, so `fetch`
  inflates it. Do not inflate it a second time.
- Settings have no paid-assistant fields (`opusPerUserPerDay`, `assistantMonthlyBudgetUsd`, `modelCheap`, `modelDeep`).
- `/v1/dev/health` and the dev sample steps have new shapes (below).

## Auth

| Method and path | Body | Response |
|---|---|---|
| POST `/v1/auth/register` | `{email, password (8-128), name?, department?}` | 201 `{ok, user, message, devVerificationToken? (dev only)}`; 403 `domain_not_allowed`, 409 `email_already_registered` |
| POST `/v1/auth/login` | `{email, password}` | `{accessToken, refreshToken, tokenType, user}`; 401 `invalid_credentials`, 403 `email_not_verified`, 429 `rate_limited` (10 per account per 5 min) |
| POST `/v1/auth/refresh` | `{refreshToken}` | same as login (the old token is spent); 401 `refresh_token_reused` revokes the family |
| POST `/v1/auth/logout` | `{refreshToken}` | `{ok}` |
| POST `/v1/auth/verify-email` | `{token}` | `{ok, email}` |
| POST `/v1/auth/resend-verification` | `{email}` | `{ok, devVerificationToken?}` |
| POST `/v1/auth/forgot-password` | `{email}` | `{ok, devResetToken?}` |
| POST `/v1/auth/reset-password` | `{token, newPassword}` | `{ok}` (all refresh tokens revoked) |
| GET `/v1/auth/me` | | `{uid, email, role, emailVerified, name, department, clubId?}` |
| GET `/v1/me` | | `{uid, email, role, clubId?}` |

No mail is sent locally: in `APP_ENV=dev` the verification and reset tokens are printed and returned.

## Own data

| Method and path | Body | Response |
|---|---|---|
| GET `/v1/users/me` | | `{uid, email, role, name, department, pushTokens, notificationPrefs, clubId?}` |
| PATCH `/v1/users/me` | any of `{name, department, pushTokens (max 5), notificationPrefs {key: bool}}` | the profile; other keys are 422 |
| GET `/v1/users/me/private/{prefs\|activity\|roadmapProgress}` | | the document, or `{}` |
| PUT `/v1/users/me/private/{doc}?merge=true` | the document (merge: deep merge) | `{ok, data}`; 400 `invalid_document` |
| GET `/v1/notifications` | | newest 30 |
| PATCH `/v1/notifications/{id}/read` | | `{ok, readAt}` |
| GET / PUT `/v1/read-later` | PUT `{bookIds}` | `{studentId, bookIds, updatedAt?}` |
| GET `/v1/stats/me` | | stats document or `{}` |
| GET `/v1/leaderboards/{period}` | | `{entries: [...]}` |
| POST `/v1/feedback` | `{reason, kind?, bookId?, titleId?, reelId?, page?}` | 201 `{ok, id}` |

## Catalog, shelves, config

| Method and path | Body / query | Response |
|---|---|---|
| GET `/v1/catalog/books` | `shelfId, department, titleIds (csv, max 30), accFrom, accTo, after, limit (max 50)` | `{items, next}`; ordered by `accNo`, pass `next` as `after`. Admins also get `currentOwner`, `history` |
| GET `/v1/catalog/books/by-ids?ids=a,b` | | `[book]` |
| GET `/v1/catalog/books/{copyId}` | | `book` |
| GET `/v1/catalog/counts` | | `{borrowed, returnPending}` |
| POST `/v1/catalog/books` (admin) | `{title, author?, category?, shelfId?, row?, description?, placement?: {slot: {shelfId, bay, row}, suggestion?, note?}}` | 201 new copy |
| PATCH `/v1/catalog/books/{copyId}` (admin) | `{title?, author?, category?, shelfId?, row?, description?}` | book |
| PUT `/v1/catalog/books/{copyId}/status` (admin) | `{status: on_shelf\|borrowed\|return_pending, unavailableUntil?, currentOwner?, historyEntry?}` | book with custody |
| DELETE `/v1/catalog/books/{copyId}` (admin) | | `{ok}` |
| GET `/v1/catalog/custody/{copyId}` | admin, or the holder | `{uid, currentOwner, history}` |
| GET `/v1/catalog/availability?dept=cse` | | `{counts: {titleId: n}, backOn: {titleId: date}}`; without `dept`: `{dept: {...}}` |
| GET `/v1/catalog/shelves` | | `[shelf]` |
| GET `/v1/catalog/titles?ids=` (admin) | | `[title]` |
| GET `/v1/config/{app\|rules\|shelfRules\|ambient}` | | document or `{}` |
| PUT `/v1/config/{doc}` (admin) | the document | `{ok, data}` |
| GET `/v1/meta/{manifest\|accession}` | | document or `{}` |

## Lending

| Method and path | Body / query | Response |
|---|---|---|
| POST `/v1/lending/request` | `{bookId}` | 201 the pending request (repeat by the same student returns it); 409 `book_locked`, `book_not_available`, `reference_copy_not_borrowable` |
| POST `/v1/lending/loans/{loanId}/return-request` | | 201 request; 403 `not_your_loan`, 409 `loan_not_active` |
| GET `/v1/lending/requests` | `status, type (borrow\|return), bookId, limit (max 500)` | own requests; admins see all; newest first |
| POST `/v1/lending/requests/{id}/approve` (admin) | | borrow: `{ok, loan}`; return: `{ok, bookId}`; 409 `request_not_pending` |
| POST `/v1/lending/requests/{id}/decline` (admin) | | `{ok}` |
| GET `/v1/lending/loans` | `status, updatedAfter, studentUid (admin), limit (max 500)` | loans, newest update first |
| POST `/v1/loans/{loanId}/renew` | | the renewed loan; 403 not yours, 404, 409 with a code such as `already_renewed` |

## Reviews

| Method and path | Body | Response |
|---|---|---|
| GET `/v1/titles/{titleId}/reviews?limit=` | | visible reviews, newest first |
| GET / PUT / DELETE `/v1/titles/{titleId}/reviews/me` | PUT `{rating 1-5, comment?}` | review or null / review / `{ok}` |
| GET `/v1/reviews/mine` | | own reviews |
| PATCH `/v1/titles/{titleId}/reviews/{uid}/status` (admin) | `{status: visible\|hidden}` | `{ok, status}` |
| POST `/v1/titles/{titleId}/reviews/{uid}/vote` | | toggles: `{ok, helpfulCount, voted}`; own review 403 |
| POST `/v1/titles/{titleId}/reviews/{uid}/report` | `{reason?}` | `{ok}` |

## Shelf work (admin)

| Method and path | Body / query | Response |
|---|---|---|
| POST `/v1/shelf/confirm-placement` | `{copyId, slot: {shelfId, bay, row}, reason: seed\|reshelve\|add\|move\|audit, suggestion?, taskId?, overrideNote?}` | `{slot, source, accepted, eventId, changed}`; one transaction. 409 `slot_full`, 422 `slot_outside_geometry`, `reference_slot` |
| GET `/v1/shelf/reshelve-tasks?status=pending` | | `[task]` |
| POST `/v1/shelf/reshelve-tasks` | `{id?, copyId, titleId?, title?, suggestion?}` | 201 task (existing id returns it) |
| PATCH `/v1/shelf/reshelve-tasks/{id}` | `{status?, doneAt?, doneBy?, finalSlot?, suggestion?}` | task |
| GET `/v1/shelf/slot-books?shelfId=&bay=&row=` | | `[book]` |
| POST `/v1/shelf/audit/commit` | `{slot, presentIds?, moveExtras?}` | `{seen, moved, failed}` |
| GET `/v1/shelf/model` | | `{counts}` |
| GET `/v1/shelf/setup-summary` | | `{shelves, suggestions, lastRun}` |
| POST `/v1/shelf/suggestions/{id}/{apply\|dismiss}` | | `{ok, status}`; 409 `stale_suggestion` |
| GET / POST `/v1/shelf/location-events` | POST `{copyId, to, reason, titleId?}` | list / 201 `{id, ok}` |

## CMS drafts

Collections are those of the old console (clubs, posts, topics, roadmaps, reels, weeklyIssues, titleContent, ...).
Admins and editors use all of them (clubs: only admins write). A club owner reads and writes posts of their club and may
change only `tagline, description, logoUrl, links, contactEmail` of their own club. Writes never change `status` or
`version`; publishing goes through `/v1/admin/content`.

| Method and path | Body / query | Response |
|---|---|---|
| GET `/v1/cms/{collection}` | `kind, clubId, status, after, limit (max 50)` | `{items, next}` newest first |
| GET `/v1/cms/{collection}/counts` | `kind, clubId` | `{draft, published, needs_review}` |
| GET `/v1/cms/{topics\|clubs}/ids` | | `[id]` |
| GET `/v1/cms/{collection}/{id}` | | document |
| POST `/v1/cms/{collection}` | the document (`id` optional) | 201; 409 `already_exists` |
| PUT `/v1/cms/{collection}/{id}` | the whole document (server-owned keys are kept) | document |
| DELETE `/v1/cms/{collection}/{id}` | only `draft` or `needs_review` | `{ok}` |

## Requests, roadmaps, assistant

| Method and path | Body / query | Response |
|---|---|---|
| GET `/v1/requests?all=true` | `all` (admin only) | `{requests: [{..., voteCount, votedByMe}]}` |
| POST `/v1/requests` | `{title, author?, topic?, roadmapStageRef?}` | `{id, duplicate, voteCount}`; 409 `already_in_library`, 429 |
| GET `/v1/requests/mine` | | `{requests}` |
| POST `/v1/requests/{id}/vote` | | `{id, voteCount}`; 409 `already_voted` |
| POST `/v1/admin/requests/{id}/status` | `{status, adminNote?}` | `{id, status, adminNote?}` |
| POST `/v1/roadmaps/custom-stage` | `{roadmapId, title, afterStageId?}` | stage with suggested books |
| POST `/v1/admin/roadmaps/recompute` | | report |
| POST `/v1/insights/misses` | `{terms?, notHeld?}` | counted |
| GET `/v1/admin/insights?weeks=8` | | summary |
| POST `/v1/assistant/ask` | `{q, context?}` | answer |
| GET `/v1/admin/assistant/stats` | | `{index, counters}` |

## Admin

| Method and path | Body | Response |
|---|---|---|
| GET `/v1/admin/roles` | | `[{uid, email, role, clubId, name, department, emailVerified}]` |
| POST `/v1/admin/roles` | `{email? or uid?, role, clubId? (club_owner)}` | `{uid, email, role, clubId?}`; not your own |
| GET `/v1/admin/packs` | | `{packs: {name: {current, history}}, dirty, configV}` |
| POST `/v1/admin/packs/publish-pending` | | `{published, roadmaps, assistant}` |
| POST `/v1/admin/packs/{name}/rebuild` | | publish result `{name, v, changed, rows, bytes, gz}` |
| POST `/v1/admin/packs/{name}/rollback` | `{toVersion?}` | publish result; 404 / 409 |
| POST `/v1/admin/content/run-due` | | `{results}` |
| POST `/v1/admin/content/remove-samples` | | counts |
| POST `/v1/admin/content/{type}/validate` | `{value, publishing?}` | `{ok, issues}` |
| POST `/v1/admin/content/{type}/approve` | `{ids}` | `{results}` |
| POST `/v1/admin/content/{type}/{id}/publish?defer=` | | `{id, status, ok, issues, packs}` |
| POST `/v1/admin/content/{type}/{id}/unpublish?defer=` | | same |
| POST `/v1/admin/import/register` | `{titles, copies, apply?, allowMissing?}` | diff or `{applied: true, summary}` |
| POST `/v1/admin/import/{type}` | `{rows, mode?, format?}` | import result |
| POST `/v1/admin/settings`, `/v1/admin/loan-rules` | `{value}` | saved document |
| POST `/v1/admin/titles/{titleId}/topics` | `{add?, remove?}` | `{topics}` |
| POST `/v1/admin/tech-weekly/draft` | | draft summary |
| GET `/v1/admin/feedback`, `/v1/admin/audit-log`, `/v1/admin/review-reports` | | newest 200 |

## Packs

| Method and path | Response |
|---|---|
| GET `/v1/packs/manifest` | manifest |
| GET `/v1/packs/{name}?v=N` | pack JSON (gzip); `v` defaults to current |
| GET `/v1/packs/ambient/{name}` | `audio/mp4` |

## Internal and dev

`/internal/ping` and `/internal/jobs/{publish-due,morning,weekly,nightly}` need the header
`X-Internal-Secret: <INTERNAL_JOB_SECRET>` (403 otherwise). `/health` is open.

In `APP_ENV=dev` only, for admins:

| Method and path | Response |
|---|---|
| GET `/v1/dev/health` | `{appEnv, database: {ok, detail}, packs: {ok, detail}}` |
| POST `/v1/dev/jobs/{morning\|nightly\|publish-due}` | job report |
| POST `/v1/dev/samples/step/{content\|packs\|loans}` | `{step, result}` |
| POST `/v1/dev/samples/clear` | counts removed |
