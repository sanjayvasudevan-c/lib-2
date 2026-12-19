# Library Navigator: features and what each one uses

## The stack

| Layer | Used |
|---|---|
| App | Expo 58, React Native 0.88, React 19, TypeScript; Android, iOS and web from one codebase |
| Styling | NativeWind 4 (Tailwind CSS 3) |
| Database and login | PostgreSQL; email/password accounts (college domain) with JWT access and refresh tokens |
| Backend | Python 3.12+, FastAPI, Pydantic, SQLAlchemy, Alembic |
| Tests | Jest, Testing Library, pytest (against PostgreSQL) |

`App.tsx` picks the screen by role: `student` gets the map, `admin` gets the catalog screen, `editor` and `club_owner` get the content screens.

Everything runs on one machine; see `README-LOCAL.md`. The API contract is in `backend/API.md`. No paid service is used.

### How students get data

Published content is packed into compressed, versioned "packs" (`backend/app/packs/`). The app reads `/v1/packs/manifest`, downloads only changed packs (`services/packs/`, `fflate`, SHA-256 check) and caches them with AsyncStorage. This keeps API traffic low. Live lists (books, loans, requests) are polled every 15 seconds and Read Later every 60.

Paths below are under `frontend/src/` unless they start with `backend/` or another top folder.

## Accounts

| Feature | What it does | Used inside |
|---|---|---|
| Sign in and roles | College email, verified before use (the token is printed by the API); the server decides the role | `screens/AuthScreen.tsx`, `services/authService.ts`, `services/authPolicy.ts`, `backend/app/auth.py`, `backend/app/roles.py`, `backend/scripts/set_role.py` |
| Access control | Who can read and write what | enforced by the API (`backend/app/auth.py`, `backend/app/api/`) |

## Finding books

| Feature | What it does | Used inside |
|---|---|---|
| 3D campus and library map | Walk the campus and library, open shelves | `screens/StudentMapScreen.tsx`, `components/map3d/`, three.js r128 (loaded from cdnjs), `react-native-webview` |
| Explore and search (partial) | Search titles, topics and content in the app | `features/explore/`, `services/search/`, `minisearch`, `services/catalogRepository.ts` |
| Title info (partial) | Summary, topics, chapters, copies, availability | `features/explore/TitleInfoScreen.tsx`, `services/contentRepository.ts`, `services/availabilityRepository.ts` |

## Borrowing

| Feature | What it does | Used inside |
|---|---|---|
| QR scan and checkout | Scan a copy label to request it | `screens/QRScannerScreen.*`; phones use `expo-camera`, web uses the browser camera (`getUserMedia`) with manual entry; `services/lendingService.ts` |
| QR generation and labels | Printable labels, at most 480 per sheet | `services/qrEngine.ts` (own ISO 18004 encoder), `services/labels/`, `components/QRCodeModal.tsx` |
| Loans and renewals | One renewal, refused if overdue or someone else is waiting | `screens/CollectionsScreen.tsx`, `services/loanRenewal.ts`, `backend/app/api/v1/loans.py` |
| Notices (in app) | Due-soon and overdue messages | `features/notifications/`, `services/notificationRepository.ts`, `backend/app/ops/` |
| Read later and reviews | Save books, post reviews | `services/readLaterService.ts`, `services/reviewRepository.ts`, `components/BookReviewModal.tsx` |
| Dashboard (partial) | Your reading stats | `features/dashboard/`, `services/statsRepository.ts` |

## Library staff

| Feature | What it does | Used inside |
|---|---|---|
| Catalog and requests | Manage books and borrow requests | `screens/AdminCatalogScreen.tsx`, `screens/admin/`, `hooks/useAdminCatalog.ts` |
| Shelf tools and audit | Suggests shelf, bay and row with a reason; audits a shelf; learns usual places | `features/admin/shelf/`, `services/shelf/`, `backend/app/shelf/`, `seed/shelf-config.json` |
| Content and settings (CMS) | Clubs, articles, events, reels, roadmaps, Tech Weekly, settings; publish and roll back | `features/admin/cms/`, `cms/`, `services/cms/`, `backend/app/cms/`, `backend/app/api/v1/admin_content.py`, `admin_packs.py` |
| Catalog import | Loads the Excel register (4,223 titles, 22,840 copies) | `backend/app/catalog/`, `openpyxl`, `backend/scripts/import_catalog.py`, `seed_local.py` |

## Student life and learning

| Feature | What it does | Used inside |
|---|---|---|
| Clubs, club pages, articles, podcasts, events | Published club content; podcasts link to outside players | `features/hub/`, `services/hubRepository.ts`, `backend/app/packs/hub.py` |
| Tech Weekly | Weekly issue of reads and repositories, with an editor | `features/weekly/`, `services/weeklyRepository.ts`, `backend/app/jobs/tech_weekly.py` |
| Reels | Short study cards with optional ambient sound, a daily limit and quiet hours | `features/reels/`, `services/reels/`, `expo-audio` |
| Reels in the CMS (partial) | Edit, preview and publish cards; "Generate from book" is written but not mounted | `services/reels/generate.ts`, `features/reels/GenerateFromBook.tsx` |
| Roadmaps | Staged reading paths with live availability and your own stages | `features/roadmaps/`, `services/roadmapRepository.ts`, `backend/app/roadmaps/` |
| Book requests | Request and vote for books | `features/requests/`, `services/requestRepository.ts` |
| Assistant | Answers from library data only; no paid AI service | `features/assistant/`; `backend/app/assistant/` (intent classifier and BM25, optional fine-tuned MiniLM ONNX) |
| Test console (development) | Lists every feature and how to try it | `features/console/` |

## Needs something outside this machine

| Feature | What is missing |
|---|---|
| Push reminders | A device build and a push provider (`services/pushRuntime.ts`) |
| Email reminders | A Brevo key (`backend/app/ops/notify.py`); without it mail is not sent |
| Scheduled jobs | No scheduler runs locally: use `backend/admin_local.py` or the test console |

Not built yet: reviews moderation (helpful votes, hide or unhide a review).

## Folders

| Folder | Holds |
|---|---|
| `frontend/` | The app |
| `backend/` | API, scripts and tests |
| `seed/` | Sample content, shelf setup, topic list |
| `../books/`, `../data/` | Book summaries and catalog data |
