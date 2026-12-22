#!/bin/bash
# Project-local Postgres (data in backend/.pgdata, port 5433). Usage: db.sh start|stop|stop-if-unused|status
set -euo pipefail
cd "$(dirname "$0")/.."
APP_BIN=/Applications/Postgres.app/Contents/Versions/latest/bin
[ -d "$APP_BIN" ] && PATH="$APP_BIN:$PATH"
export LC_ALL=en_US.UTF-8
DATA="$PWD/.pgdata"
PORT=5433
# Sized for one person and a catalogue of thousands, not for a server.
SMALL="-c shared_buffers=32MB -c max_connections=20 -c jit=off -c min_wal_size=32MB -c max_wal_size=128MB"

case "${1:-start}" in
  start)
    if [ ! -f "$DATA/PG_VERSION" ]; then
      initdb -D "$DATA" -U moviebox --auth=trust -E UTF8 >/dev/null
    fi
    if ! pg_ctl -D "$DATA" status >/dev/null 2>&1; then
      pg_ctl -D "$DATA" -o "-p $PORT -h 127.0.0.1 -k '' $SMALL" -l "$DATA/server.log" -w start >/dev/null
    fi
    for db in moviebox moviebox_test; do
      if [ -z "$(psql -h 127.0.0.1 -p $PORT -U moviebox -d postgres -Atc "select 1 from pg_database where datname='$db'")" ]; then
        createdb -h 127.0.0.1 -p $PORT -U moviebox "$db"
      fi
      psql -q -h 127.0.0.1 -p $PORT -U moviebox -d "$db" -c "set client_min_messages=warning; create extension if not exists vector"
    done
    echo "Postgres ready on 127.0.0.1:$PORT" ;;
  stop-if-unused)
    others=$(psql -h 127.0.0.1 -p $PORT -U moviebox -d postgres -Atc "select count(*) from pg_stat_activity where backend_type = 'client backend' and pid <> pg_backend_pid()")
    if [ "$others" = 0 ]; then pg_ctl -D "$DATA" -m fast stop; else echo "Database still in use, left running"; fi ;;
  stop) pg_ctl -D "$DATA" -m fast stop ;;
  status) pg_ctl -D "$DATA" status ;;
  *) echo "usage: db.sh start|stop|stop-if-unused|status" >&2; exit 1 ;;
esac
