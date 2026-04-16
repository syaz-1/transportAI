#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:9000}"
SESSION_ID="${SESSION_ID:-relationship-smoke-$(date +%s)}"

echo "[1/3] Health check"
curl -sS "$BASE_URL/health" | python3.9 -c 'import sys,json; print(json.dumps(json.load(sys.stdin), indent=2))'

echo "[2/3] Running relationship-analysis regression"
BASE_URL="$BASE_URL" SESSION_ID="$SESSION_ID" python3.9 - <<'PY'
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
    dashboard = body.get("dashboard", {})
    results.append(
        {
            "question": question,
            "sql": body.get("sql", ""),
            "answer": body.get("answer", ""),
            "suggestions": body.get("suggestions", []) or [],
            "scope": str(dashboard.get("scopeLabel", "") or ""),
            "summary": str(dashboard.get("summary", "") or ""),
            "trend": dashboard.get("trendData", []) or [],
            "mode": dashboard.get("modeData", []) or [],
            "chart_meta": dashboard.get("chartMeta", {}) or {},
            "top_mode": str(dashboard.get("topMode", "") or ""),
        }
    )

failures: list[str] = []

t1, t2, t3, t4, t5, t6 = results

station_name = str((t1["mode"][0] if t1["mode"] else {}).get("mode", "")).strip()
check("RIDERSHIP_RAPIDRAIL_OD" in t1["sql"], "busiest station query path", "station ranking should use the OD-backed station dataset", failures)
check(bool(station_name), "busiest station result", "first turn should return one station result", failures)
check("year-to-date" in t1["scope"].lower(), "busiest station scope", f"scope is '{t1['scope']}'", failures)

check("move" in t2["answer"].lower() or "relationship" in t2["answer"].lower(), "same-direction answer wording", "relationship answer should read like a natural comparison", failures)
check(bool(t2["trend"]), "same-direction trend data", "relationship answer should populate comparison trend data", failures)
check(len(t2["mode"]) == 2, "same-direction comparison totals", "relationship answer should populate scope totals for the station and network", failures)
check(t2["chart_meta"].get("trendTitle") == "Indexed Trend Comparison", "same-direction chart title", "relationship answer should use indexed comparison chart metadata", failures)
check(station_name in str(t2["trend"][0]), "same-direction station carry-forward", f"relationship answer should keep the prior station '{station_name}'", failures)
check("through 31 mar 2026" in t2["scope"].lower(), "same-direction shared scope", f"scope is '{t2['scope']}'", failures)

check("March increase" not in t3["answer"], "drivers natural answer", "driver answer should explain the month-to-month change naturally instead of echoing the prompt", failures)
check("Station Contribution to Change" == t3["chart_meta"].get("comparisonTitle"), "drivers comparison title", "driver analysis should label the contribution chart clearly", failures)
check(len(t3["mode"]) >= 3, "drivers mode data", "driver analysis should rank multiple station contributors", failures)
check("feb 2026" in t3["answer"].lower() and "mar 2026" in t3["answer"].lower(), "drivers comparison months", "driver analysis should name the compared months", failures)

check("correlated" in t4["answer"].lower() or "move most like" in t4["answer"].lower(), "correlation answer wording", "correlation ranking should explain the relationship naturally", failures)
check(t4["chart_meta"].get("comparisonValueName") == "Correlation x100", "correlation chart value name", "correlation ranking should label its bar metric correctly", failures)
check(len(t4["mode"]) == 5, "correlation result size", "correlation ranking should return the top 5 aligned stations", failures)
check(bool(t4["trend"]), "correlation trend comparison", "correlation ranking should include indexed trend comparison lines", failures)

check("AG07: Masjid Jamek" in t5["sql"], "explicit station trend query", "explicit station trend should still work after relationship analysis turns", failures)
check(bool(t5["trend"]), "explicit station trend data", "explicit station trend should still return trend data", failures)

check("overall ridership" in t6["answer"].lower(), "compare ridership answer wording", "compare trend question should use overall ridership wording", failures)
check(t6["chart_meta"].get("trendTitle") == "Indexed Trend Comparison", "compare ridership chart title", "compare trend question should reuse indexed comparison chart metadata", failures)
check("Overall Ridership" in str(t6["trend"][0]), "compare ridership baseline line", "compare trend question should plot the overall ridership baseline", failures)
check("AG07: Masjid Jamek" in str(t6["trend"][0]), "compare ridership station carry-forward", "compare trend question should reuse the recent station context", failures)

print("\nRelationship snapshot:")
for idx, turn in enumerate(results, start=1):
    first_mode = (turn["mode"][0] if turn["mode"] else {}).get("mode")
    first_trend = (turn["trend"][0] if turn["trend"] else {})
    print(json.dumps({
        "turn": idx,
        "question": turn["question"],
        "scope": turn["scope"],
        "summary": turn["summary"],
        "chartMeta": turn["chart_meta"],
        "firstMode": first_mode,
        "firstTrend": first_trend,
    }, ensure_ascii=False))

if failures:
    print("\nRelationship regression FAILED", file=sys.stderr)
    for item in failures:
        print(f"- {item}", file=sys.stderr)
    sys.exit(1)

print("\nRelationship regression PASSED")
PY

echo "[3/3] Completed"
