#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

backend_port="${APEX_DEV_BACKEND_PORT:-8000}"
frontend_port="${APEX_DEV_FRONTEND_PORT:-5173}"
backend_url="http://127.0.0.1:$backend_port"
backend_pid=
frontend_pid=

cleanup() {
  for pid in "$frontend_pid" "$backend_pid"; do
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      # Signal child process group if available, then fall back to direct PID.
      pkill -TERM -P "$pid" 2>/dev/null || true
      kill -TERM "$pid" 2>/dev/null || true
    fi
  done
  # Brief grace period so open SSE/WebSocket streams cannot hang shutdown indefinitely.
  for _ in 1 2 3 4 5; do
    alive=false
    for pid in "$frontend_pid" "$backend_pid"; do
      if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
        alive=true
      fi
    done
    [[ "$alive" == false ]] && break
    sleep 0.3
  done
  for pid in "$frontend_pid" "$backend_pid"; do
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      pkill -KILL -P "$pid" 2>/dev/null || true
      kill -KILL "$pid" 2>/dev/null || true
    fi
    if [[ -n "$pid" ]]; then
      wait "$pid" 2>/dev/null || true
    fi
  done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ ! -x .venv/bin/uvicorn || ! -f frontend/node_modules/vite/bin/vite.js ]]; then
  echo "Install the Python and frontend dependencies listed in README.md first." >&2
  exit 1
fi

# Report occupied ports before either process starts.
.venv/bin/python - "$backend_port" "$frontend_port" <<'PY'
import socket
import sys

try:
    ports = [int(value) for value in sys.argv[1:]]
    if len(set(ports)) != 2 or any(not 1 <= port <= 65535 for port in ports):
        raise ValueError
except ValueError:
    sys.exit("Set distinct development ports between 1 and 65535.")

for port in ports:
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", port))
        except OSError as exc:
            sys.exit(f"Cannot start APEX on port {port}: {exc}")
PY

.venv/bin/uvicorn apex.api.main:app --app-dir backend --host 127.0.0.1 --port "$backend_port" &
backend_pid=$!

ready=false
for ((attempt = 0; attempt < 30; attempt++)); do
  if ! kill -0 "$backend_pid" 2>/dev/null; then
    echo "APEX backend exited before it was ready." >&2
    exit 1
  fi
  if curl -fsS --max-time 1 "$backend_url/api/v1/health" >/dev/null 2>&1; then
    ready=true
    break
  fi
  sleep 1
done

if [[ "$ready" != true ]]; then
  echo "APEX backend never became ready at $backend_url." >&2
  exit 1
fi

cd frontend
APEX_API_PROXY_TARGET="$backend_url" node node_modules/vite/bin/vite.js --port "$frontend_port" --strictPort &
frontend_pid=$!

while kill -0 "$backend_pid" 2>/dev/null && kill -0 "$frontend_pid" 2>/dev/null; do
  sleep 1
done

echo "An APEX development server exited. Shutting down the stack." >&2
exit 1
