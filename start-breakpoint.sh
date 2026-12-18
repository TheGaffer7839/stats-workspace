#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x backend/.venv/bin/python || backend/uv.lock -nt backend/.venv/pyvenv.cfg || backend/pyproject.toml -nt backend/.venv/pyvenv.cfg ]]; then
  command -v uv >/dev/null || { echo "Install uv to provision Python 3.11."; exit 1; }
  (cd backend && uv sync --locked --python 3.11)
fi
if [[ ! -x frontend/node_modules/.bin/next || frontend/package-lock.json -nt frontend/node_modules/.package-lock.json ]]; then
  (cd frontend && npm ci)
fi
(
  cd backend
  args=(-m uvicorn api.main:app --reload --reload-dir evidence --reload-dir api --host 127.0.0.1)
  if [[ -f .env ]]; then args+=(--env-file .env); fi
  exec .venv/bin/python "${args[@]}"
) &
api=$!
trap 'kill "$api" 2>/dev/null || true' EXIT
echo "Waiting for FastAPI (first startup may build the font cache)…"
for n in {1..180}; do
  kill -0 "$api" 2>/dev/null || { wait "$api"; exit 1; }
  if curl -fsS http://127.0.0.1:8000/docs >/dev/null 2>&1; then
    cd frontend
    npm run dev -- --hostname 127.0.0.1
    exit
  fi
  sleep 1
done
echo "Backend did not start within 180 seconds."
exit 1
