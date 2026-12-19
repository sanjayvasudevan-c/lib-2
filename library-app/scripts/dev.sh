#!/usr/bin/env bash
# One-command local run: PostgreSQL + FastAPI + Expo web. Safe to run again.
# Settings come from the environment, then backend/.env (created on first run), then the defaults below.
#   NO_WEB=1       start only the database and the API
#   SETUP_ONLY=1   install, create and seed, then exit
#   USE_DOCKER=0   use a local PostgreSQL install even if Docker is running
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
ENV_FILE="$BACKEND_DIR/.env"
VENV="$BACKEND_DIR/.venv"
PYTHON="$VENV/bin/python"

need() { command -v "$1" >/dev/null 2>&1 || { echo "Missing '$1'. $2" >&2; exit 1; }; }
need "${PYTHON_BIN:-python3}" "Install Python 3.12 or newer."
[[ "${NO_WEB:-0}" == 1 ]] || need npm "Install Node.js 22 or newer."

# --- backend/.env: random secrets for this machine; never committed ---------------------------------------------
if [[ ! -f "$ENV_FILE" ]]; then
  echo "Creating backend/.env with random secrets..."
  (umask 077 && "${PYTHON_BIN:-python3}" - "$BACKEND_DIR/.env.example" "$ENV_FILE" <<'PY'
import pathlib, re, secrets, sys
text = pathlib.Path(sys.argv[1]).read_text()
for name in ("JWT_SECRET", "INTERNAL_JOB_SECRET"):
    text = re.sub(rf"^{name}=.*$", f"{name}={secrets.token_urlsafe(48)}", text, flags=re.M)
pathlib.Path(sys.argv[2]).write_text(text)
PY
  )
fi
# Read KEY=value lines without running them as shell (keeps JSON values intact). The environment wins.
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ "$line" =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.+)$ ]] || continue
  [[ -n "${!BASH_REMATCH[1]+set}" ]] || export "${BASH_REMATCH[1]}=${BASH_REMATCH[2]}"
done < "$ENV_FILE"

export APP_ENV="${APP_ENV:-dev}"
export COLLEGE_DOMAIN="${COLLEGE_DOMAIN:-cit.edu.in}"
API_HOST="${API_HOST:-127.0.0.1}"
API_PORT="${API_PORT:-8765}"
WEB_PORT="${WEB_PORT:-8081}"
PG_PORT="${PG_PORT:-5433}"
PG_DATA="${PG_DATA:-$ROOT_DIR/.pgdata}"
export CORS_ORIGINS="${CORS_ORIGINS:-[\"http://localhost:$WEB_PORT\",\"http://127.0.0.1:$WEB_PORT\"]}"

port_open() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

if port_open "$API_PORT"; then
  echo "Port $API_PORT is already in use. Stop whatever uses it, or set API_PORT." >&2
  exit 1
fi

# --- dependencies -------------------------------------------------------------------------------------------------
[[ -x "$PYTHON" ]] || "${PYTHON_BIN:-python3}" -m venv "$VENV"
if [[ ! -f "$VENV/.installed" || "$BACKEND_DIR/requirements.txt" -nt "$VENV/.installed" ]]; then
  echo "Installing Python packages..."
  # A venv made by uv has no pip.
  "$PYTHON" -m pip --version >/dev/null 2>&1 || "$PYTHON" -m ensurepip --upgrade >/dev/null
  "$PYTHON" -m pip install -q -r "$BACKEND_DIR/requirements.txt"
  touch "$VENV/.installed"
fi
if [[ "${NO_WEB:-0}" != 1 ]]; then
  if [[ ! -f "$FRONTEND_DIR/node_modules/.package-lock.json" || "$FRONTEND_DIR/package-lock.json" -nt "$FRONTEND_DIR/node_modules/.package-lock.json" ]]; then
    echo "Installing npm packages..."
    (cd "$FRONTEND_DIR" && npm ci --no-audit --no-fund)
  fi
fi

# --- PostgreSQL ---------------------------------------------------------------------------------------------------
if [[ -z "${DATABASE_URL:-}" ]]; then
  export DATABASE_URL="postgresql+psycopg://library:library_dev_password@127.0.0.1:${PG_PORT}/library_nav"
  if port_open "$PG_PORT"; then
    echo "Using the PostgreSQL already listening on port $PG_PORT."
  elif [[ "${USE_DOCKER:-1}" == 1 ]] && docker info >/dev/null 2>&1; then
    echo "Starting PostgreSQL with Docker Compose on port $PG_PORT..."
    POSTGRES_PORT="$PG_PORT" docker compose -f "$ROOT_DIR/docker-compose.yml" up -d --wait postgres
  else
    for d in /usr/lib/postgresql/*/bin /usr/pgsql-*/bin; do [[ -x "$d/initdb" ]] && PATH="$PATH:$d"; done
    need initdb "Install the PostgreSQL server package, or Docker."
    need pg_ctl "Install the PostgreSQL server package, or Docker."
    echo "Starting local PostgreSQL ($PG_DATA, port $PG_PORT)..."
    [[ -f "$PG_DATA/PG_VERSION" ]] || initdb -D "$PG_DATA" -U library --auth=trust --encoding=UTF8 --no-locale >/dev/null
    pg_ctl -D "$PG_DATA" -l "$PG_DATA/postgres.log" -w -o "-k /tmp -p $PG_PORT -c listen_addresses=127.0.0.1" start >/dev/null
  fi
  "$PYTHON" - "$PG_PORT" <<'PY'
import sys, psycopg
with psycopg.connect(host="127.0.0.1", port=int(sys.argv[1]), user="library", password="library_dev_password",
                     dbname="postgres", autocommit=True, connect_timeout=15) as c:
    for name in ("library_nav", "library_nav_test"):
        if not c.execute("select 1 from pg_database where datname = %s", (name,)).fetchone():
            c.execute(f'create database "{name}"')
            print(f"created database {name}")
PY
fi

cd "$BACKEND_DIR"
echo "Running migrations..."
"$PYTHON" -m alembic upgrade head
echo "Seeding the database (only adds what is missing)..."
"$PYTHON" scripts/seed_local.py
[[ "${SETUP_ONLY:-0}" != 1 ]] || { echo "Setup done."; exit 0; }

# --- API and web app ----------------------------------------------------------------------------------------------
echo "Starting the API on http://$API_HOST:$API_PORT ..."
"$PYTHON" -m uvicorn main:app --host "$API_HOST" --port "$API_PORT" --reload --reload-dir app &
API_PID=$!
trap 'kill "$API_PID" 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM

for _ in $(seq 60); do
  port_open "$API_PORT" && break
  kill -0 "$API_PID" 2>/dev/null || { echo "The API failed to start." >&2; exit 1; }
  sleep 0.5
done
echo "API ready: http://127.0.0.1:$API_PORT/docs"

if [[ "${NO_WEB:-0}" == 1 ]]; then
  wait "$API_PID"
else
  cd "$FRONTEND_DIR"
  export EXPO_PUBLIC_API_URL="${EXPO_PUBLIC_API_URL:-http://127.0.0.1:$API_PORT}"
  export EXPO_PUBLIC_COLLEGE_DOMAIN="${EXPO_PUBLIC_COLLEGE_DOMAIN:-$COLLEGE_DOMAIN}"
  export EXPO_PUBLIC_APP_ENV="${EXPO_PUBLIC_APP_ENV:-development}"
  export EXPO_PUBLIC_ALLOW_DEV_QUICK_LOGIN="${EXPO_PUBLIC_ALLOW_DEV_QUICK_LOGIN:-true}"
  npx expo start --web --port "$WEB_PORT"
fi
