#!/usr/bin/env bash
# Build and run an isolated judge-preview from the committed checkout.
# Never modifies the running production build, its database, or the tunnel.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
# A linked Git worktree can reuse a trusted local checkout's installed
# dependencies and ignored environment files without copying credentials.
DEPS_ROOT="$(cd "${BREAKPOINT_DEPENDENCY_ROOT:-$ROOT}" && pwd -P)"
ENV_ROOT="$(cd "${BREAKPOINT_ENV_ROOT:-$DEPS_ROOT}" && pwd -P)"
mode=production
live=0
monid_only=0
nebius=0
for arg in "$@"; do
  case "$arg" in
    --dev) mode=dev ;;
    --live) live=1 ;;
    --monid-only) monid_only=1 ;;
    --nebius) nebius=1 ;;
    *) echo "Usage: $0 [--dev] [--live | --monid-only | --nebius]"; exit 2 ;;
  esac
done
if (( live + monid_only + nebius > 1 )); then
  echo "Choose only one provider mode: --live, --monid-only, or --nebius."; exit 2
fi
for port in 3100 8010; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $port is occupied. Stop only the previous preview, then retry."; exit 1
  fi
done
[[ -x "$DEPS_ROOT/backend/.venv/bin/python" && -x "$DEPS_ROOT/frontend/node_modules/.bin/next" ]] || {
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
revision="$(git -C "$ROOT" rev-parse HEAD)"
tip="${revision:0:7}"
export BREAKPOINT_BUILD_REVISION="$revision" NEXT_PUBLIC_BREAKPOINT_REVISION="$revision"
echo "Previewing committed revision $tip in an isolated directory."
git -C "$ROOT" archive "$revision" | tar -x -C "$QA"
# Clone on APFS if supported. Copy instead of symlinking to avoid Next/Turbopack
# resolving node_modules outside the isolated project root.
if ! cp -cR "$DEPS_ROOT/frontend/node_modules" "$QA/frontend/node_modules" 2>/dev/null; then
  rm -rf "$QA/frontend/node_modules"
  cp -R "$DEPS_ROOT/frontend/node_modules" "$QA/frontend/node_modules"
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
  [[ ! -f "$ENV_ROOT/backend/.env" ]] || backend_args+=(--env-file "$ENV_ROOT/backend/.env")
  for file in "$ENV_ROOT/frontend/.env" "$ENV_ROOT/frontend/.env.local"; do
    if [[ -f "$file" ]]; then
      frontend_env+=("--env-file=$file")
      frontend_env_count=$((frontend_env_count+1))
    fi
  done
  echo "Live free Monid and configured OpenUI enabled; paid shopping route disarmed."
elif [[ "$nebius" -eq 1 ]]; then
  # Read individual values without evaluating the .env as shell code.
  read_backend_env(){
    "$DEPS_ROOT/backend/.venv/bin/python" -c 'from dotenv import dotenv_values; import sys; sys.stdout.write(dotenv_values(sys.argv[1]).get(sys.argv[2]) or "")' "$ENV_ROOT/backend/.env" "$1"
  }
  monid_key="$(read_backend_env MONID_API_KEY)"
  nebius_key="$(read_backend_env NEBIUS_API_KEY)"
  nebius_base="$(read_backend_env NEBIUS_BASE_URL)"
  nebius_model="$(read_backend_env NEBIUS_MODEL)"
  nebius_base="${nebius_base:-https://api.tokenfactory.eu-south1.nebius.com/v1}"
  nebius_model="${nebius_model:-deepseek-ai/DeepSeek-V4.1-Flash-1017}"
  case "$nebius_base" in
    https://api.tokenfactory.eu-south1.nebius.com/v1|https://api.tokenfactory.eu-south1.nebius.com/v1/|https://api.tokenfactory.nebius.com/v1|https://api.tokenfactory.nebius.com/v1/) ;;
    *) echo "Unsupported Nebius URL. Use the official Token Factory v1 URL."; exit 1 ;;
  esac
  if [[ -z "$monid_key" || -z "$nebius_key" ]]; then
    echo "Set MONID_API_KEY and NEBIUS_API_KEY in backend/.env first."; exit 1
  fi
  export MONID_API_KEY='' THESYS_API_KEY=''
  echo "Nebius-powered planning and OpenUI layout generation; Monid free routes only."
elif [[ "$monid_only" -eq 1 ]]; then
  # Load just the Monid key, not the rest of the backend or frontend env.
  # Keep the value in a non-exported shell variable until the backend starts.
  monid_key="$("$DEPS_ROOT/backend/.venv/bin/python" -c 'from dotenv import dotenv_values; import sys; sys.stdout.write(dotenv_values(sys.argv[1]).get("MONID_API_KEY") or "")' "$ENV_ROOT/backend/.env")"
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
  if [[ "$monid_only" -eq 1 || "$nebius" -eq 1 ]]; then
    export MONID_API_KEY="$monid_key"
  fi
  if [[ "$nebius" -eq 1 ]]; then
    export LLM_BASE_URL="$nebius_base" LLM_API_KEY="$nebius_key" LLM_MODEL="$nebius_model"
    export LLM_DISABLE_THINKING=1
  fi
  exec "$DEPS_ROOT/backend/.venv/bin/python" "${backend_args[@]}"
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
  if [[ "$nebius" -eq 1 ]]; then
    # Existing OpenUI endpoints accept an OpenAI-compatible provider. Map the
    # server-side key here; it is never exposed through NEXT_PUBLIC variables.
    export THESYS_API_KEY="$nebius_key" OPENUI_BASE_URL="$nebius_base" OPENUI_MODEL="$nebius_model"
    export OPENUI_DISABLE_THINKING=1
  fi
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
