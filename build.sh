#!/bin/bash
# Builds the pages into frontend/out, only if their code has changed.
set -euo pipefail
cd "$(dirname "$0")/frontend"
if [ ! -f out/index.html ] || [ -n "$(find app components lib *.ts *.mjs package.json -newer out/index.html -print -quit)" ]; then
  echo "Building the pages..."
  LOG="$(mktemp)"
  # An empty address means "same server as the page".
  NEXT_PUBLIC_API_URL= node_modules/.bin/next build >"$LOG" 2>&1 || { cat "$LOG"; exit 1; }
  rm -f "$LOG"
fi
