#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:9000}"
SESSION_ID="${SESSION_ID:-context-smoke-$(date +%s)}"

echo "[1/4] Health check"
curl -sS "$BASE_URL/health" | python3.9 -c 'import sys,json; print(json.dumps(json.load(sys.stdin), indent=2))'

echo "[2/4] Causal question (should include cautious reasoning + context association if available)"
Q1='why did passenger trips increase in first week of june 2019?'
curl -sS -X POST "$BASE_URL/chat" -H 'Content-Type: application/json' \
  -d "{\"question\":\"$Q1\",\"session_id\":\"$SESSION_ID\"}" \
  | python3.9 -c 'import sys,json; d=json.load(sys.stdin); print("Q:", "why did passenger trips increase in first week of june 2019?"); print("SQL:", d.get("sql")); print("A:", d.get("answer")); print("Summary:", d.get("dashboard",{}).get("summary"));'

echo "[3/4] Suggestion question (should show limited-data mode)"
Q2='what suggestion can you give with this data?'
curl -sS -X POST "$BASE_URL/chat" -H 'Content-Type: application/json' \
  -d "{\"question\":\"$Q2\",\"session_id\":\"$SESSION_ID\"}" \
  | python3.9 -c 'import sys,json; d=json.load(sys.stdin); print("Q:", "what suggestion can you give with this data?"); print("A:", d.get("answer")); print("Summary:", d.get("dashboard",{}).get("summary"));'

echo "[4/4] Monthly trend SQL sanity"
Q3='what is the trend in 2019 by monthly?'
curl -sS -X POST "$BASE_URL/chat" -H 'Content-Type: application/json' \
  -d "{\"question\":\"$Q3\",\"session_id\":\"$SESSION_ID\"}" \
  | python3.9 -c 'import sys,json; d=json.load(sys.stdin); print("SQL:", d.get("sql")); print("A:", d.get("answer"));'
