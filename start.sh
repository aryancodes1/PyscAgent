#!/usr/bin/env bash
# Installs what is missing, then runs the backend (8000) and the frontend (3000, or FRONTEND_PORT). Ctrl+C stops both.
set -euo pipefail
cd "$(dirname "$0")"
port=${FRONTEND_PORT:-3000}

command -v npm >/dev/null || { echo "Node.js is missing. Install it from https://nodejs.org (version 22 or newer)."; exit 1; }

if [ ! -x backend/.venv/bin/python ]; then
  python=""
  for candidate in python3.14 python3.13 python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
      python=$candidate
      break
    fi
  done
  [ -n "$python" ] || { echo "Python 3.11 or newer is missing. Install it from https://www.python.org/downloads/."; exit 1; }
  "$python" -m venv backend/.venv
fi
backend/.venv/bin/python -m pip install --quiet --disable-pip-version-check -r backend/requirements.txt

if [ ! -f backend/.env ]; then
  cp backend/.env.example backend/.env
  echo "Created backend/.env. Put your API keys there, then run this again."
fi
# Never replaces an existing key: that would make saved conversations unreadable.
if ! grep -Eq '^ENCRYPTION_KEY=.+' backend/.env; then
  backend/.venv/bin/python - <<'PY'
import base64, os, pathlib
env = pathlib.Path("backend/.env")
lines = [line for line in env.read_text().splitlines() if not line.startswith("ENCRYPTION_KEY=")]
lines.append("ENCRYPTION_KEY=" + base64.urlsafe_b64encode(os.urandom(32)).decode())
env.write_text("\n".join(lines) + "\n")
PY
  chmod 600 backend/.env
  echo "Made an ENCRYPTION_KEY in backend/.env. Keep a copy: without it, saved conversations can't be read."
fi
[ -d frontend/node_modules ] || (cd frontend && npm install)

# The backend only answers pages it knows.
[ "$port" = 3000 ] || export FRONTEND_ORIGINS="${FRONTEND_ORIGINS:-http://localhost:$port,http://127.0.0.1:$port}"

trap 'kill 0' EXIT
(cd backend && exec .venv/bin/python -m uvicorn app.main:app --port 8000 --ws-max-size 131072 --reload --reload-dir app) &
(cd frontend && exec npm run dev -- --port "$port") &
echo "Open http://localhost:$port"
wait
