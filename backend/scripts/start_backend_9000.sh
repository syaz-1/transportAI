#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

STARTUP_TIMEOUT_SECONDS="${STARTUP_TIMEOUT_SECONDS:-15}"

if [[ -x "${ROOT_DIR}/.venv39/bin/python" ]]; then
  # shellcheck disable=SC1091
  source "${ROOT_DIR}/.venv39/bin/activate"
fi

read_backend_setting() {
  python -c "from backend.config import settings; print(getattr(settings.api, '$1'))"
}

PORT="${PORT:-$(read_backend_setting port)}"
HOST="${HOST:-$(read_backend_setting host)}"
PID_FILE="${ROOT_DIR}/backend/.uvicorn_${PORT}.pid"
LOG_FILE="${ROOT_DIR}/backend/uvicorn_${PORT}.log"
HEALTH_HOST="${HEALTH_HOST:-127.0.0.1}"
HEALTH_URL="${HEALTH_URL:-http://${HEALTH_HOST}:${PORT}/health}"

# Stop stale PID from previous run if exists
if [[ -f "$PID_FILE" ]]; then
  OLD_PID="$(cat "$PID_FILE" || true)"
  if [[ -n "$OLD_PID" ]] && kill -0 "$OLD_PID" 2>/dev/null; then
    kill "$OLD_PID" 2>/dev/null || true
    sleep 1
  fi
  rm -f "$PID_FILE"
fi

# Free requested port from any stale listener
if command -v lsof >/dev/null 2>&1; then
  mapfile -t PIDS < <(lsof -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)
  if [[ "${#PIDS[@]}" -gt 0 ]]; then
    kill "${PIDS[@]}" 2>/dev/null || true
    sleep 1
    mapfile -t PIDS2 < <(lsof -tiTCP:"$PORT" -sTCP:LISTEN 2>/dev/null || true)
    if [[ "${#PIDS2[@]}" -gt 0 ]]; then
      kill -9 "${PIDS2[@]}" 2>/dev/null || true
    fi
  fi
fi

if command -v setsid >/dev/null 2>&1; then
  nohup setsid uvicorn backend.main:app --host "$HOST" --port "$PORT" > "$LOG_FILE" 2>&1 < /dev/null &
else
  nohup uvicorn backend.main:app --host "$HOST" --port "$PORT" > "$LOG_FILE" 2>&1 < /dev/null &
fi
NEW_PID=$!
echo "$NEW_PID" > "$PID_FILE"

deadline=$((SECONDS + STARTUP_TIMEOUT_SECONDS))
while (( SECONDS < deadline )); do
  if ! kill -0 "$NEW_PID" 2>/dev/null; then
    echo "Backend process exited before health check passed. Check log: $LOG_FILE" >&2
    tail -n 80 "$LOG_FILE" >&2 || true
    exit 1
  fi

  if command -v curl >/dev/null 2>&1; then
    if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
      echo "Backend started. PID=$NEW_PID HOST=$HOST PORT=$PORT"
      echo "Health: $HEALTH_URL"
      echo "Log: $LOG_FILE"
      exit 0
    fi
  fi

  sleep 1
done

echo "Backend did not become healthy within ${STARTUP_TIMEOUT_SECONDS}s. Check log: $LOG_FILE" >&2
tail -n 80 "$LOG_FILE" >&2 || true
exit 1
