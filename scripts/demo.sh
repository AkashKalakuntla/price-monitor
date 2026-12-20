#!/usr/bin/env bash
# Simulates a week of daily checks against the demo store.
# Each "day" restarts the store with a new STORE_DAY, so prices and stock move,
# then runs the monitor once. Needs DATABASE_URL to point at an empty database.
set -euo pipefail
cd "$(dirname "$0")/.."

DAYS="${DAYS:-7}"
PORT="${STORE_PORT:-8001}"
PY="${PYTHON:-python}"
export STORE_URL="http://127.0.0.1:${PORT}"
export REQUEST_DELAY_S="${REQUEST_DELAY_S:-0.2}"
FETCHER="${FETCHER:-http}"
OUT="${EXPORT_DIR:-sample_output}"

for day in $(seq 1 "$DAYS"); do
  STORE_DAY="$day" "$PY" -m uvicorn demo_store.app:app --port "$PORT" --log-level warning &
  store_pid=$!
  for _ in $(seq 1 50); do
    curl -sf "$STORE_URL/robots.txt" >/dev/null && break
    sleep 0.1
  done
  echo "== store day $day =="
  "$PY" -m monitor.run --fetcher "$FETCHER" --export-dir "$OUT"
  kill "$store_pid"
  wait "$store_pid" 2>/dev/null || true
done
