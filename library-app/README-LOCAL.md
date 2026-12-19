# Running Library Navigator Locally (FastAPI + PostgreSQL + Expo Web)

No Firebase project or paid plan is required.

## Quick start (one command)

```bash
cd library-app
chmod +x scripts/dev.sh
./scripts/dev.sh
```

`scripts/dev.sh` automatically:
1. Starts PostgreSQL (uses `docker compose up -d postgres` if Docker is available, otherwise starts a local cluster at `.pgdata/` on port `5433`).
2. Runs `alembic upgrade head`.
3. Runs `python scripts/seed_local.py` (idempotent).
4. Starts the FastAPI API on `http://127.0.0.1:8000` (API docs at `http://127.0.0.1:8000/docs`).
5. Starts Expo web on `http://localhost:8081`.

## Sample accounts (seeded by `seed_local.py`)

Password for all demo accounts: `DemoPass123!` (override with `SEED_PASSWORD`).

| Role | Email | Notes |
|---|---|---|
| `student` | `student@cit.edu.in` | 3D map, search, borrowing, loans, notices, reels, roadmaps, assistant |
| `admin` | `admin@cit.edu.in` | Catalog, lending approve/return, shelf tools, CMS publish, audit log |
| `editor` | `editor@cit.edu.in` | Draft-only CMS content editing |
| `club_owner` | `clubowner@cit.edu.in` | Scoped to `coding-club` only |

To change a user's role from the CLI:

```bash
cd library-app/backend
.venv/bin/python scripts/set_role.py --email someone@cit.edu.in --role editor
```

## Reaching the local API from a phone on the same Wi-Fi

Phones cannot reach `127.0.0.1`. Start Expo with your computer's LAN IP:

```bash
export EXPO_PUBLIC_API_URL=http://<YOUR_LAN_IP>:8000
cd library-app/frontend && npx expo start
```

Make sure `<YOUR_LAN_IP>` is allowed in `CORS_ORIGINS` (for web) and port `8000` is open on your local firewall.

## Resetting the database

```bash
cd library-app/backend
.venv/bin/alembic downgrade base
.venv/bin/alembic upgrade head
.venv/bin/python scripts/seed_local.py
```

## Running the PostgreSQL integration & permission tests

```bash
cd library-app/backend
.venv/bin/pytest tests/test_api_postgres_permissions.py -v
```
