#!/usr/bin/env bash
# Run the backend and frontend together for local development.
#
#   scripts/dev.sh                                   # backend :8000, frontend :5173
#   BACKEND_PORT=8011 FRONTEND_PORT=5183 scripts/dev.sh
#
# Installs dependencies on first run, refuses to start on a busy port, waits for
# the backend to be healthy, prints the URLs, and stops both servers on Ctrl-C.
# Written for bash 3.2 (the macOS default).

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
BACKEND_URL="http://127.0.0.1:${BACKEND_PORT}"

die() {
  echo "error: $*" >&2
  exit 1
}

require() {
  command -v "$1" >/dev/null 2>&1 || die "$1 is not installed. $2"
}

port_in_use() {
  if command -v lsof >/dev/null 2>&1; then
    lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1
  else
    (echo >"/dev/tcp/127.0.0.1/$1") >/dev/null 2>&1
  fi
}

# Kill a process and everything it started (uv -> uvicorn, npm -> vite).
kill_tree() {
  local child
  for child in $(pgrep -P "$1" 2>/dev/null); do
    kill_tree "$child"
  done
  kill "$1" 2>/dev/null || true
}

# Prefix every output line with a label so the two logs stay readable.
label() {
  awk -v tag="$1" '{ print tag " " $0; fflush() }'
}

require uv "See https://docs.astral.sh/uv/getting-started/installation/"
require npm "Install Node.js 20.19+ or 22.12+ from https://nodejs.org/"
require curl "It is used to wait for the backend to be healthy."

for port in "$BACKEND_PORT" "$FRONTEND_PORT"; do
  if port_in_use "$port"; then
    die "port $port is already in use. Pick free ports, e.g.
  BACKEND_PORT=8011 FRONTEND_PORT=5183 $0"
  fi
done

if [ ! -d "$ROOT/backend/.venv" ]; then
  echo "Installing backend dependencies (uv sync)..."
  (cd "$ROOT/backend" && uv sync)
fi
if [ ! -d "$ROOT/frontend/node_modules" ]; then
  echo "Installing frontend dependencies (npm ci)..."
  (cd "$ROOT/frontend" && npm ci)
fi

BACKEND_PID=""
FRONTEND_PID=""
cleanup() {
  trap - INT TERM EXIT
  echo
  echo "Stopping servers..."
  if [ -n "$FRONTEND_PID" ]; then kill_tree "$FRONTEND_PID"; fi
  if [ -n "$BACKEND_PID" ]; then kill_tree "$BACKEND_PID"; fi
  wait 2>/dev/null || true
}
# Ctrl-C and `kill` are a normal stop: clean up and exit without an error.
trap 'cleanup; exit 0' INT TERM
trap cleanup EXIT

(cd "$ROOT/backend" && exec uv run fastapi dev --host 127.0.0.1 --port "$BACKEND_PORT") \
  > >(label "[backend] ") 2>&1 &
BACKEND_PID=$!

(cd "$ROOT/frontend" && VITE_API_URL="$BACKEND_URL" exec npm run dev -- --port "$FRONTEND_PORT" --strictPort) \
  > >(label "[frontend]") 2>&1 &
FRONTEND_PID=$!

# Wait up to 30 seconds for the backend to answer its health check.
for _ in $(seq 1 60); do
  curl -sf "$BACKEND_URL/api/v1/health" >/dev/null 2>&1 && break
  kill -0 "$BACKEND_PID" 2>/dev/null || die "the backend exited during startup; see the [backend] log above."
  sleep 0.5
done
curl -sf "$BACKEND_URL/api/v1/health" >/dev/null 2>&1 || die "the backend did not become healthy within 30s."

cat <<EOF

  morning-brief is running
    App       http://localhost:${FRONTEND_PORT}
    API docs  ${BACKEND_URL}/docs
  Press Ctrl-C to stop both servers.

EOF

# bash 3.2 has no `wait -n`: poll until either server exits, then stop the other.
while kill -0 "$BACKEND_PID" 2>/dev/null && kill -0 "$FRONTEND_PID" 2>/dev/null; do
  sleep 1
done
echo "A server stopped; shutting down the other." >&2
exit 1
