#!/bin/bash
# Runs MovieBox at http://localhost:3000 as a single process, plus the database. Ctrl+C stops it.
set -euo pipefail
cd "$(dirname "$0")"
./backend/scripts/db.sh start
./build.sh
cd backend
echo "MovieBox: http://localhost:3000"
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 3000 --no-access-log
