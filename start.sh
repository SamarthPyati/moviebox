#!/bin/bash
# Runs MovieBox at http://localhost:3000 as a single process, plus the database. Ctrl+C stops it.
set -euo pipefail
cd "$(dirname "$0")"
./backend/scripts/db.sh start
cd frontend
if [ ! -f out/index.html ] || [ -n "$(find app components lib *.ts *.mjs package.json -newer out/index.html -print -quit)" ]; then
  echo "Building the pages..."
  LOG="$(mktemp)"
  # An empty address means "same server as the page".
  NEXT_PUBLIC_API_URL= node_modules/.bin/next build >"$LOG" 2>&1 || { cat "$LOG"; exit 1; }
  rm -f "$LOG"
fi
cd ../backend
echo "MovieBox: http://localhost:3000"
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 3000 --no-access-log
