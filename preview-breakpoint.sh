#!/usr/bin/env bash
# Build and run an isolated judge-preview from the committed checkout.
# Never modifies the running production build, its database, or the tunnel.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
mode=production
live=0
monid_only=0
for arg in "$@"; do
  case "$arg" in
    --dev) mode=dev ;;
    --live) live=1 ;;
    --monid-only) monid_only=1 ;;
    *) echo "Usage: $0 [--dev] [--live | --monid-only]"; exit 2 ;;
  esac
done
if [[ "$live" -eq 1 && "$monid_only" -eq 1 ]]; then
  echo "Choose either --live or --monid-only, not both."; exit 2
fi
for port in 3100 8010; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $port is occupied. Stop only the previous preview, then retry."; exit 1
  fi
done
[[ -x "$ROOT/backend/.venv/bin/python" && -x "$ROOT/frontend/node_modules/.bin/next" ]] || {
  echo "Install project dependencies first using start-breakpoint.sh."; exit 1
}
umask 077
QA="$(mktemp -d "${TMPDIR:-/tmp}/breakpoint-judge.XXXXXX")"
api_pid=""
web_pid=""
cleanup(){
  [[ -z "$web_pid" ]] || kill "$web_pid" 2>/dev/null || true
  [[ -z "$api_pid" ]] || kill "$api_pid" 2>/dev/null || true
  [[ -z "$web_pid" ]] || wait "$web_pid" 2>/dev/null || true
  [[ -z "$api_pid" ]] || wait "$api_pid" 2>/dev/null || true
  rm -rf "$QA"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
tip="$(git -C "$ROOT" rev-parse --short HEAD)"
echo "Previewing committed revision $tip in an isolated directory."
git -C "$ROOT" archive HEAD | tar -x -C "$QA"
# Clone on APFS if supported. Copy instead of symlinking to avoid Next/Turbopack
# resolving node_modules outside the isolated project root.
if ! cp -cR "$ROOT/frontend/node_modules" "$QA/frontend/node_modules" 2>/dev/null; then
  rm -rf "$QA/frontend/node_modules"
  cp -R "$ROOT/frontend/node_modules" "$QA/frontend/node_modules"
fi
export BREAKPOINT_PUBLIC_DEMO=1
export BREAKPOINT_EVIDENCE_HOURLY=30
export BREAKPOINT_COMPOSE_HOURLY=30
export STATS_DB="$QA/preview.sqlite3"
export BACKEND_URL=http://127.0.0.1:8010
export NEXT_PUBLIC_API_URL=/api/backend
export NEXT_PUBLIC_USE_MOCK=false
export NEXT_TELEMETRY_DISABLED=1
export LLM_BASE_URL='' LLM_API_KEY='' LLM_MODEL=''
backend_args=(-m uvicorn api.main:app --host 127.0.0.1 --port 8010)
frontend_env=()
frontend_env_count=0
if [[ "$live" -eq 1 ]]; then
  [[ ! -f "$ROOT/backend/.env" ]] || backend_args+=(--env-file "$ROOT/backend/.env")
  for file in "$ROOT/frontend/.env" "$ROOT/frontend/.env.local"; do
    if [[ -f "$file" ]]; then
      frontend_env+=("--env-file=$file")
      frontend_env_count=$((frontend_env_count+1))
    fi
  done
  echo "Live free Monid and configured OpenUI enabled; paid shopping route disarmed."
elif [[ "$monid_only" -eq 1 ]]; then
  # Load just the Monid key, not the rest of the backend or frontend env.
  # Keep the value in a non-exported shell variable until the backend starts.
  monid_key="$("$ROOT/backend/.venv/bin/python" -c 'from dotenv import dotenv_values; import sys; sys.stdout.write(dotenv_values(sys.argv[1]).get("MONID_API_KEY") or "")' "$ROOT/backend/.env")"
  if [[ -z "$monid_key" ]]; then
    echo "Set MONID_API_KEY in backend/.env first."; exit 1
  fi
  export MONID_API_KEY='' THESYS_API_KEY=''
  echo "Live free Monid enabled on backend only; OpenUI and other LLM calls disabled."
else
  export MONID_API_KEY='' THESYS_API_KEY=''
  echo "Keyless preview (offline and deterministic inputs)."
fi
(
  cd "$QA/backend"
  if [[ "$monid_only" -eq 1 ]]; then
    export MONID_API_KEY="$monid_key"
  fi
  exec "$ROOT/backend/.venv/bin/python" "${backend_args[@]}"
) &
api_pid=$!
for ((n=0;n<90;n++)); do
  kill -0 "$api_pid" 2>/dev/null || { echo "Preview backend failed to start."; exit 1; }
  if curl -fsS http://127.0.0.1:8010/healthz >/dev/null 2>&1; then break; fi
  sleep 1
done
curl -fsS http://127.0.0.1:8010/healthz >/dev/null
cd "$QA/frontend"
# Bash 3.2 + nounset does not support an empty array expansion.
next_cli(){
  if [[ "$frontend_env_count" -gt 0 ]]; then
    exec node "${frontend_env[@]}" node_modules/next/dist/bin/next "$@"
  else
    exec node node_modules/next/dist/bin/next "$@"
  fi
}
if [[ "$mode" == production ]]; then
  echo "Building production preview (independent of the public build)..."
  (next_cli build)
  echo "Preview ready at http://127.0.0.1:3100 — public port 3000 untouched."
  (next_cli start --hostname 127.0.0.1 --port 3100) &
else
  echo "Starting development preview at http://127.0.0.1:3100."
  (next_cli dev --hostname 127.0.0.1 --port 3100) &
fi
web_pid=$!
wait "$web_pid"
