#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:9000}"
SESSION_ID_A="${SESSION_ID_A:-demo-showcase-a-$(date +%s)}"
SESSION_ID_B="${SESSION_ID_B:-demo-showcase-b-$(date +%s)}"
SESSION_ID_C="${SESSION_ID_C:-demo-showcase-c-$(date +%s)}"

echo "[1/4] Health check"
curl -sS "$BASE_URL/health" | python3.9 -c 'import sys,json; print(json.dumps(json.load(sys.stdin), indent=2))'

echo "[2/4] Validating Use Case 1: Executive Demand Briefing"
BASE_URL="$BASE_URL" SESSION_ID="$SESSION_ID_A" python3.9 - <<'PY'
import json
import os
import re
import sys
import urllib.request
from typing import Optional

BASE_URL = os.environ["BASE_URL"].rstrip("/")
SESSION_ID = os.environ["SESSION_ID"]
URL = f"{BASE_URL}/chat"

QUESTIONS = [
    "what is ridership?",
    "show monthly trend for last month",
    "which mode is the busiest?",
    "show it weekly",
    "what is lrt?",
    "which station is the busiest?",
    "remind me what OD means",
    "show trend for it",
    "how much history do those station records go back?",
    "from this period, which is the busiest station",
    "show the daily trend for it",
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
    render_meta = dashboard.get("renderMeta", {}) or {}
    results.append(
        {
            "question": question,
            "sql": body.get("sql", ""),
            "answer": body.get("answer", ""),
            "summary": str(dashboard.get("summary", "") or ""),
            "scope": str(dashboard.get("scopeLabel", "") or ""),
            "trend": dashboard.get("trendData", []) or [],
            "mode": dashboard.get("modeData", []) or [],
            "render_mode": str(render_meta.get("mode", "") or ""),
            "show_charts": bool(render_meta.get("showCharts")),
        }
    )

failures: list[str] = []
t1, t2, t3, t4, t5, t6, t7, t8, t9, t10, t11 = results

top_mode = str((t3["mode"][0] if t3["mode"] else {}).get("mode", "")).strip()
focus_station = str((t6["mode"][0] if t6["mode"] else {}).get("mode", "")).strip()
coverage_station = str((t10["mode"][0] if t10["mode"] else {}).get("mode", "")).strip()

check(t1["sql"] == "", "ridership definition text-only", "definition should not generate SQL", failures)
check("passenger trips" in t1["answer"].lower(), "ridership definition wording", "definition should explain ridership in plain language", failures)

check(bool(t2["trend"]), "monthly trend chart", "trend question should return chart data", failures)
check(t2["render_mode"] == "trend", "monthly trend render mode", f"render mode is '{t2['render_mode']}'", failures)

check(bool(top_mode), "busiest mode result", "mode question should return one top mode", failures)
check(t3["scope"] == t2["scope"], "busiest mode scope carry-forward", f"scope stayed '{t3['scope']}'", failures)
check(t3["show_charts"], "busiest mode chart enabled", "single-result mode ranking should still expose chart data", failures)

check("TRUNC(RIDERSHIP_DATE, 'IW')" in t4["sql"], "weekly follow-up SQL", "weekly follow-up should stay on the prior mode", failures)
check(f"MODE_NAME = '{top_mode}'" in t4["sql"], "weekly follow-up mode carry-forward", f"weekly follow-up should stay on mode '{top_mode}'", failures)

check(t5["sql"] == "", "LRT definition text-only", "LRT definition should not generate SQL", failures)
check("light rail transit" in t5["answer"].lower(), "LRT definition wording", "definition should explain LRT plainly", failures)

check("RIDERSHIP_RAPIDRAIL_OD" in t6["sql"], "station query path", "station question should switch to OD-backed station data", failures)
check(bool(focus_station), "station result", "station question should return one station", failures)

check(t7["sql"] == "", "OD definition text-only", "OD definition should not generate SQL", failures)
check("origin and destination" in t7["answer"].lower(), "OD definition wording", "definition should explain OD plainly", failures)

check("RIDERSHIP_RAPIDRAIL_OD" in t8["sql"], "station trend SQL", "follow-up trend should stay on station data", failures)
check(focus_station in t8["sql"], "station trend carry-forward", f"follow-up trend should stay on station '{focus_station}'", failures)

check(t9["sql"] == "", "station coverage text-only", "coverage answer should not generate SQL", failures)
check(re.search(r"\b\d{2} \w{3} \d{4}\b.*\b\d{2} \w{3} \d{4}\b", t9["answer"]) is not None, "station coverage date range", "coverage answer should include readable dates", failures)

check("RIDERSHIP_RAPIDRAIL_OD" in t10["sql"], "from this period station SQL", "follow-up should use the coverage period for station analytics", failures)
check(bool(coverage_station), "from this period station result", "follow-up should return one station", failures)
check(t10["scope"] == t9["scope"], "from this period scope carry-forward", f"scope stayed '{t10['scope']}'", failures)

check("GROUP BY RIDERSHIP_DATE" in t11["sql"], "daily station trend SQL", "daily trend should stay on the most recent station", failures)
check(coverage_station in t11["sql"], "daily station trend carry-forward", f"daily trend should stay on station '{coverage_station}'", failures)
check(bool(t11["trend"]), "daily station trend chart", "daily trend should return chart data", failures)

if failures:
    print("\nUse Case 1 validation FAILED", file=sys.stderr)
    for item in failures:
        print(f"- {item}", file=sys.stderr)
    sys.exit(1)

print("\nUse Case 1 validation PASSED")
PY

echo "[3/4] Validating Use Case 2: Station-to-Network Relationship Analysis"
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
    "which station is the busiest this year?",
    "does it move in the same direction as overall rail usage?",
    "which stations explain the March increase?",
    "which top stations are most correlated with overall rail trend this year?",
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
            "summary": str(dashboard.get("summary", "") or ""),
            "scope": str(dashboard.get("scopeLabel", "") or ""),
            "trend": dashboard.get("trendData", []) or [],
            "mode": dashboard.get("modeData", []) or [],
            "chart_meta": dashboard.get("chartMeta", {}) or {},
        }
    )

failures: list[str] = []
t1, t2, t3, t4, t5, t6 = results
station_name = str((t1["mode"][0] if t1["mode"] else {}).get("mode", "")).strip()

check(bool(station_name), "relationship warmup station", "first turn should return one station", failures)
check(bool(t2["trend"]) and len(t2["mode"]) == 2, "same-direction comparison output", "same-direction answer should return comparison data", failures)
check("Indexed Trend Comparison" == t2["chart_meta"].get("trendTitle"), "same-direction chart title", "comparison chart should be labeled clearly", failures)
check(len(t3["mode"]) >= 3, "driver ranking output", "driver question should return multiple contributing stations", failures)
check("Correlation x100" == t4["chart_meta"].get("comparisonValueName"), "correlation metric label", "correlation ranking should label the score clearly", failures)
check(bool(t4["trend"]), "correlation trend output", "correlation ranking should include trend comparison lines", failures)
check("AG07: Masjid Jamek" in t5["sql"], "explicit station trend reset", "explicit station trend should refresh a known station focus before the final comparison", failures)
check(bool(t5["trend"]), "explicit station trend output", "explicit station trend should return chart data", failures)
check("overall ridership" in t6["answer"].lower(), "overall ridership wording", "final answer should clearly reference overall ridership", failures)
check(bool(t6["trend"]), "overall ridership comparison output", "final comparison should return trend data", failures)
check("AG07: Masjid Jamek" in str(t6["trend"][0]), "relationship station carry-forward", "final comparison should stay on AG07: Masjid Jamek", failures)

if failures:
    print("\nUse Case 2 validation FAILED", file=sys.stderr)
    for item in failures:
        print(f"- {item}", file=sys.stderr)
    sys.exit(1)

print("\nUse Case 2 validation PASSED")
PY

echo "[4/4] Validating Use Case 3: Feedback Capture"
BASE_URL="$BASE_URL" SESSION_ID="$SESSION_ID_C" python3.9 - <<'PY'
import json
import os
import sys
import urllib.request

BASE_URL = os.environ["BASE_URL"].rstrip("/")
SESSION_ID = os.environ["SESSION_ID"]

payload = {
    "session_id": SESSION_ID,
    "message_id": "demo-feedback-message",
    "question": "what is the busiest route this year",
    "answer": "Based on 2026 year-to-date (through 31 Mar 2026), RAIL_MRT_KAJANG is the top mode in your query with 22,678,160 passenger trips.",
    "sql": "SELECT MODE_NAME, SUM(RIDERSHIP) AS RIDERSHIP FROM RIDERSHIP WHERE RIDERSHIP_DATE BETWEEN DATE '2026-01-01' AND DATE '2026-03-31' GROUP BY MODE_NAME ORDER BY RIDERSHIP DESC FETCH FIRST 1 ROWS ONLY",
    "feedback_type": "negative",
    "issue_type": "wrong_answer",
    "comment": "Demo smoke test for route-versus-mode phrasing.",
    "dashboard": {
        "summary": "Showing top usage mode from your query: RAIL_MRT_KAJANG",
        "scopeLabel": "2026 year-to-date (through 31 Mar 2026)"
    }
}

request = urllib.request.Request(
    f"{BASE_URL}/feedback",
    data=json.dumps(payload).encode("utf-8"),
    headers={"Content-Type": "application/json"},
)

with urllib.request.urlopen(request, timeout=120) as resp:
    body = json.loads(resp.read().decode("utf-8"))

feedback_id = str(body.get("feedback_id", "")).strip()
status = str(body.get("status", "")).strip().lower()

if not feedback_id or status != "saved":
    print("Use Case 3 validation FAILED", file=sys.stderr)
    print(json.dumps(body, indent=2), file=sys.stderr)
    sys.exit(1)

print(json.dumps({"feedback_id": feedback_id, "status": status}, indent=2))
print("\nUse Case 3 validation PASSED")
PY
