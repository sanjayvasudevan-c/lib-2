#!/usr/bin/env bash
set -euo pipefail

# One-command local dev runner for Library Navigator (PostgreSQL + FastAPI + Expo web)
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
PGDATA="$ROOT_DIR/.pgdata"
PG_PORT="${PG_PORT:-5433}"

export DATABASE_URL="${DATABASE_URL:-postgresql+psycopg://library:library_dev_password@127.0.0.1:${PG_PORT}/library_nav}"
export APP_ENV="${APP_ENV:-dev}"
export COLLEGE_DOMAIN="${COLLEGE_DOMAIN:-cit.edu.in}"
export JWT_SECRET="${JWT_SECRET:-dev-insecure-change-me-in-production-32bytes}"
export INTERNAL_JOB_SECRET="${INTERNAL_JOB_SECRET:-dev-internal-job-secret}"
export EXPO_PUBLIC_API_URL="${EXPO_PUBLIC_API_URL:-http://127.0.0.1:8000}"

if command -v docker >/dev/null 2>&1 && [[ "${USE_DOCKER:-1}" == "1" ]]; then
  echo "Starting PostgreSQL via Docker Compose..."
  docker compose -f "$ROOT_DIR/docker-compose.yml" up -d postgres
else
  echo "Docker not available; ensuring local PostgreSQL cluster at $PGDATA (port $PG_PORT)..."
  if [[ ! -d "$PGDATA" ]]; then
    initdb -D "$PGDATA" -U library --auth=trust --encoding=UTF8 --no-locale
  fi
  if ! pg_isready -h 127.0.0.1 -p "$PG_PORT" >/dev/null 2>&1; then
    pg_ctl -D "$PGDATA" -l "$PGDATA/postgres.log" -o "-k /tmp -p ${PG_PORT} -c listen_addresses=127.0.0.1" start
    psql -h 127.0.0.1 -p "$PG_PORT" -U library -d postgres -tc "SELECT 1 FROM pg_database WHERE datname = 'library_nav'" | grep -q 1 \
      || psql -h 127.0.0.1 -p "$PG_PORT" -U library -d postgres -c "CREATE DATABASE library_nav;"
    psql -h 127.0.0.1 -p "$PG_PORT" -U library -d postgres -tc "SELECT 1 FROM pg_database WHERE datname = 'library_nav_test'" | grep -q 1 \
      || psql -h 127.0.0.1 -p "$PG_PORT" -U library -d postgres -c "CREATE DATABASE library_nav_test;"
  fi
fi

PYTHON="$BACKEND_DIR/.venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  PYTHON="python3"
fi

echo "Running Alembic migrations..."
(cd "$BACKEND_DIR" && "$PYTHON" -m alembic upgrade head)

echo "Seeding database (idempotent)..."
(cd "$BACKEND_DIR" && "$PYTHON" scripts/seed_local.py)

echo "Starting FastAPI backend on http://127.0.0.1:8000 ..."
(cd "$BACKEND_DIR" && "$PYTHON" -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload) &
API_PID=$!

cleanup() {
  echo "Stopping API (PID $API_PID)..."
  kill "$API_PID" 2>/dev/null || true
}
trap cleanup EXIT

echo "Starting Expo web..."
cd "$FRONTEND_DIR" && npx expo start --web
