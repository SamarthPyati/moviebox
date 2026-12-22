#!/bin/bash
# For changing the code: reloads on every edit, and uses far more memory than start.sh.
# Starts the database, API (:8000) and web app (:3000). Ctrl+C stops the API and web app.
set -euo pipefail
cd "$(dirname "$0")"
./backend/scripts/db.sh start
trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
(cd backend && exec .venv/bin/python -m uvicorn app.main:app --reload --reload-dir app --port 8000) &
(cd frontend && exec node_modules/.bin/next dev --port 3000) &
wait
