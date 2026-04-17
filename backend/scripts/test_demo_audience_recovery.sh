#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:9000}"
SESSION_ID_A="${SESSION_ID_A:-demo-audience-a-$(date +%s)}"
SESSION_ID_B="${SESSION_ID_B:-demo-audience-b-$(date +%s)}"

echo "[1/3] Health check"
curl -sS "$BASE_URL/health" | python3.9 -c 'import sys,json; print(json.dumps(json.load(sys.stdin), indent=2))'

echo "[2/3] Validating audience takeover recovery in the same chat"
BASE_URL="$BASE_URL" SESSION_ID="$SESSION_ID_A" python3.9 - <<'PY'
import json
import os
import sys
import urllib.request
from typing import Optional

BASE_URL = os.environ["BASE_URL"].rstrip("/")
SESSION_ID = os.environ["SESSION_ID"]
URL = f"{BASE_URL}/chat"

QUESTIONS = [
    "which station is the busiest this year?",
    "which mode had the highest passenger trips this year?",
    "show the trend for AG07: Masjid Jamek",
    "compare station trend and total ridership trend for this year",
]


def post(question: str, session_id: Optional[str]) -> dict:
    payload = {"question": question}
    if session_id:
        payload["session_id"] = session_id
    req = urllib.request.Request(
        URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check(condition: bool, label: str, detail: str, failures: list[str]) -> None:
    prefix = "PASS" if condition else "FAIL"
    print(f"{prefix}: {label} - {detail}")
    if not condition:
        failures.append(f"{label}: {detail}")


results = []
session_id = SESSION_ID
for question in QUESTIONS:
    body = post(question, session_id)
    session_id = body.get("session_id", session_id)
    dashboard = body.get("dashboard", {}) or {}
    results.append(
        {
            "question": question,
            "answer": body.get("answer", ""),
            "sql": body.get("sql", ""),
            "intent": str(body.get("intentFamily", "") or "").strip().lower(),
            "summary": str(dashboard.get("summary", "") or ""),
            "scope": str(dashboard.get("scopeLabel", "") or ""),
            "trend": dashboard.get("trendData", []) or [],
            "mode": dashboard.get("modeData", []) or [],
            "chart_meta": dashboard.get("chartMeta", {}) or {},
        }
    )

failures: list[str] = []
t1, t2, t3, t4 = results

seed_station = str((t1["mode"][0] if t1["mode"] else {}).get("mode", "")).strip()
mode_name = str((t2["mode"][0] if t2["mode"] else {}).get("mode", "")).strip()

check(bool(seed_station), "seed station result", "first turn should return one station", failures)
check("RIDERSHIP_RAPIDRAIL_OD" in t1["sql"], "seed station dataset", "seed station should use OD-backed station data", failures)

check(bool(mode_name), "audience mode interruption result", "audience interruption should still answer normally", failures)
check("GROUP BY MODE_NAME" in t2["sql"], "audience mode interruption SQL", "mode interruption should use headline mode ranking", failures)

check("AG07: Masjid Jamek" in t3["sql"], "explicit station recovery SQL", "explicit station restatement should recover the demo flow", failures)
check(bool(t3["trend"]), "explicit station recovery trend", "explicit station restatement should return trend data", failures)

check("overall ridership" in t4["answer"].lower(), "post-recovery comparison wording", "final comparison should clearly reference overall ridership", failures)
check(bool(t4["trend"]), "post-recovery comparison trend", "final comparison should return trend data", failures)
check("AG07: Masjid Jamek" in str(t4["trend"][0]), "post-recovery station carry-forward", "final comparison should stay on AG07: Masjid Jamek after the interruption", failures)

if failures:
    print("\nAudience takeover recovery FAILED", file=sys.stderr)
    for item in failures:
        print(f"- {item}", file=sys.stderr)
    sys.exit(1)

print("\nAudience takeover recovery PASSED")
PY

echo "[3/3] Validating fresh-chat reset after an audience interruption"
BASE_URL="$BASE_URL" SESSION_ID="$SESSION_ID_B" python3.9 - <<'PY'
import json
import os
import sys
import urllib.request
from typing import Optional

BASE_URL = os.environ["BASE_URL"].rstrip("/")
SESSION_ID = os.environ["SESSION_ID"]
URL = f"{BASE_URL}/chat"

QUESTIONS = [
    "does it move in the same direction as overall rail usage?",
    "which station is the busiest this year?",
    "does it move in the same direction as overall rail usage?",
]


def post(question: str, session_id: Optional[str]) -> dict:
    payload = {"question": question}
    if session_id:
        payload["session_id"] = session_id
    req = urllib.request.Request(
        URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check(condition: bool, label: str, detail: str, failures: list[str]) -> None:
    prefix = "PASS" if condition else "FAIL"
    print(f"{prefix}: {label} - {detail}")
    if not condition:
        failures.append(f"{label}: {detail}")


results = []
session_id = SESSION_ID
for question in QUESTIONS:
    body = post(question, session_id)
    session_id = body.get("session_id", session_id)
    dashboard = body.get("dashboard", {}) or {}
    results.append(
        {
            "question": question,
            "answer": body.get("answer", ""),
            "sql": body.get("sql", ""),
            "summary": str(dashboard.get("summary", "") or ""),
            "scope": str(dashboard.get("scopeLabel", "") or ""),
            "trend": dashboard.get("trendData", []) or [],
            "mode": dashboard.get("modeData", []) or [],
            "chart_meta": dashboard.get("chartMeta", {}) or {},
        }
    )

failures: list[str] = []
t1, t2, t3 = results

station_name = str((t2["mode"][0] if t2["mode"] else {}).get("mode", "")).strip()

check(t1["sql"] == "", "fresh-chat relationship clarification SQL", "fresh chat should not guess a station for the comparison", failures)
check("need one station name first" in t1["answer"].lower(), "fresh-chat relationship clarification wording", "fresh chat should ask for a station before running the comparison", failures)

check(bool(station_name), "fresh-chat seeded station", "seed turn should return one station", failures)
check("RIDERSHIP_RAPIDRAIL_OD" in t2["sql"], "fresh-chat seeded station dataset", "seed turn should use OD-backed station data", failures)

check(bool(t3["trend"]) and len(t3["mode"]) == 2, "fresh-chat comparison after seeding", "after reseeding, the relationship comparison should work normally", failures)
check("Indexed Trend Comparison" == t3["chart_meta"].get("trendTitle"), "fresh-chat comparison chart title", "comparison should expose indexed chart metadata", failures)
check(station_name in str(t3["trend"][0]), "fresh-chat comparison station carry-forward", f"comparison should stay on station '{station_name}' after reseeding", failures)

if failures:
    print("\nFresh-chat reset recovery FAILED", file=sys.stderr)
    for item in failures:
        print(f"- {item}", file=sys.stderr)
    sys.exit(1)

print("\nFresh-chat reset recovery PASSED")
PY
