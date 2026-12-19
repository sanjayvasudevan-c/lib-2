# Running Library Navigator locally (PostgreSQL + FastAPI + Expo)

Everything runs on your computer. No cloud account or paid plan is needed.

## What you need

- Python 3.12 or newer (with `venv`)
- Node.js 22 or newer
- PostgreSQL 16 or newer (the server programs `initdb` and `pg_ctl`), or Docker with Compose

## Quick start

```bash
git clone <repository> && cd <repository>/library-app
./scripts/dev.sh
```

On the first run the script creates `backend/.venv`, installs the Python and npm packages, writes `backend/.env` with random
secrets for this machine, starts PostgreSQL (Docker if it is running, otherwise a private cluster in `.pgdata/`), creates the
`library_nav` and `library_nav_test` databases, runs the migrations, loads the data, and starts:

- the API on http://127.0.0.1:8765 (interactive docs at `/docs`)
- the web app on http://localhost:8081

Ctrl+C stops the API and the web app. PostgreSQL keeps running; stop it with `pg_ctl -D .pgdata stop` or
`docker compose stop postgres`.

| Variable | Default | Meaning |
|---|---|---|
| `API_PORT` / `API_HOST` | `8765` / `127.0.0.1` | where the API listens |
| `WEB_PORT` | `8081` | Expo web |
| `PG_PORT` / `PG_DATA` | `5433` / `.pgdata` | PostgreSQL started by the script |
| `DATABASE_URL` | derived from `PG_PORT` | set it to use your own database (the script then starts none) |
| `NO_WEB=1` | | database and API only |
| `SETUP_ONLY=1` | | install and seed, then exit |
| `USE_DOCKER=0` | | use the local PostgreSQL even if Docker is running |

Set them in the shell or in `backend/.env`. Use one checkout per database: published packs are files in `packs-data/`, their
list is in the database.

With `APP_ENV=dev` there is no cron to set up: the API runs reminders, stats and the leaderboard, scheduled
publishing and the weekly draft when it starts and every 5 minutes after. `DEV_SCHEDULER=0` turns that off.

## Demo accounts

Password: `DemoPass123!` (`SEED_PASSWORD` changes it for accounts that do not exist yet).

| Role | Email | What it can do |
|---|---|---|
| student | `student@cit.edu.in`, `student2@cit.edu.in` | map, search, borrowing, loans, notices, reels, roadmaps, assistant |
| admin | `admin@cit.edu.in` | catalog, approve and return, shelf tools, content publishing |
| editor | `editor@cit.edu.in` | content drafts |
| club owner | `clubowner@cit.edu.in` | posts of the `sample-tech-circle` club |

New accounts must verify their email. No mail is sent: the API prints the verification token (and password reset tokens) in its
console; enter it on the sign-in screen under "Verify email" or "Forgot password?".

To change a role (if you use another database, set `DATABASE_URL` first):

```bash
cd backend
.venv/bin/python scripts/set_role.py --email someone@cit.edu.in --role editor
```

## A phone on the same Wi-Fi

```bash
API_HOST=0.0.0.0 EXPO_PUBLIC_API_URL=http://<your-LAN-IP>:8765 ./scripts/dev.sh
```

This exposes the development API, with its demo accounts, to your network. Use it only on a network you trust. The Android
emulator needs no setting: without `EXPO_PUBLIC_API_URL` the app uses `10.0.2.2:8765`.

## Reset the database

This deletes all local data. Stop `dev.sh` first and keep PostgreSQL running (use your `PG_PORT` if you changed it).

```bash
backend/.venv/bin/python -c "import psycopg; psycopg.connect('host=127.0.0.1 port=5433 user=library password=library_dev_password dbname=postgres', autocommit=True).execute('drop database if exists library_nav with (force)')"
rm -rf packs-data
SETUP_ONLY=1 ./scripts/dev.sh
```

## Tests

```bash
cd backend && .venv/bin/python -m pytest -q          # needs PostgreSQL running; wipes only library_nav_test
cd frontend && npm run typecheck && PACK_PYTHON=$PWD/../backend/.venv/bin/python npm test
```

With a different `PG_PORT`, set `TEST_DATABASE_URL` (and `DATABASE_URL`) to match.
