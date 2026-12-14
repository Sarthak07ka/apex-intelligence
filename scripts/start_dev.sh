#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "Starting APEX Intelligence Backend (FastAPI on :8000)..."
.venv/bin/uvicorn apex.api.main:app --app-dir backend --host 127.0.0.1 --port 8000 &
BACK_PID=$!

trap 'kill $BACK_PID 2>/dev/null || true' EXIT

echo "Starting APEX Intelligence Frontend (Vite on :5173)..."
cd "$ROOT_DIR/frontend"
npm run dev
