#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:9000}"
SESSION_ID="${SESSION_ID:-behavior-switch-smoke-$(date +%s)}"

echo "[1/3] Health check"
curl -sS "$BASE_URL/health" | python3.9 -c 'import sys,json; print(json.dumps(json.load(sys.stdin), indent=2))'

echo "[2/3] Running behavior-switch conversational regression"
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
    "show monthly trend for last 3 months",
    "which mode is the busiest?",
    "show it weekly",
    "show the station trend for AG07: Masjid Jamek",
    "what is the top 2 station",
    "show the trend for that 2 station",
    "how many dates are in this dataset?",
    "show daily trend for this year",
    "which station is the busiest?",
    "show trend for it",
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
            "scope": str(dashboard.get("scopeLabel", "") or ""),
            "summary": str(dashboard.get("summary", "") or ""),
            "trend": dashboard.get("trendData", []) or [],
            "mode": dashboard.get("modeData", []) or [],
        }
    )

failures: list[str] = []

t1, t2, t3, t4, t5, t6, t7, t8, t9, t10 = results

check("TRUNC(RIDERSHIP_DATE, 'MM')" in t1["sql"], "monthly scope trend SQL", "first turn should build a monthly trend query", failures)
check(bool(t1["trend"]), "monthly scope trend dashboard", "first turn should populate trend data", failures)
check(t1["scope"].lower().startswith("last 3 months"), "monthly scope label", f"scope is '{t1['scope']}'", failures)

top_mode = str((t2["mode"][0] if t2["mode"] else {}).get("mode", "")).strip()
check("GROUP BY MODE_NAME" in t2["sql"], "mode comparison SQL", "busiest mode should use mode grouping", failures)
check("FETCH FIRST 1 ROWS ONLY" in t2["sql"], "mode ranking limit", "busiest mode should fetch only one row", failures)
check(bool(top_mode), "mode comparison result", "busiest mode should return one mode item", failures)
check(t2["scope"] == t1["scope"], "mode comparison scope carry-forward", f"scope stayed '{t2['scope']}'", failures)

check("TRUNC(RIDERSHIP_DATE, 'IW')" in t3["sql"], "weekly trend SQL", "weekly follow-up should switch trend grain", failures)
check(f"MODE_NAME = '{top_mode}'" in t3["sql"], "weekly trend focus carry-forward", f"weekly follow-up should stay on mode '{top_mode}'", failures)
check(bool(t3["trend"]), "weekly trend dashboard", "weekly follow-up should return trend data", failures)
check(t3["scope"] == t1["scope"], "weekly trend scope carry-forward", f"scope stayed '{t3['scope']}'", failures)

check("RIDERSHIP_RAPIDRAIL_OD" in t4["sql"], "station trend dataset switch", "station trend should switch to the OD-backed station query path", failures)
check("AG07: Masjid Jamek" in t4["sql"], "station trend exact station", "station trend should target the requested coded station", failures)
check("KJ13: Masjid Jamek" not in t4["sql"], "station trend exact station only", "station trend should not expand to the other Masjid Jamek code", failures)
check(bool(t4["trend"]), "station trend dashboard", "station trend should return trend data", failures)
check(t4["scope"] == t1["scope"], "station trend scope carry-forward", f"scope stayed '{t4['scope']}'", failures)

top_stations = [str(item.get("mode", "")).strip() for item in t5["mode"] if str(item.get("mode", "")).strip()]
check("FETCH FIRST 2 ROWS ONLY" in t5["sql"], "top 2 station SQL", "top 2 station query should request two rows", failures)
check(len(top_stations) == 2, "top 2 station results", "top 2 station query should return exactly two stations", failures)
check(t5["scope"] == t4["scope"], "top 2 station scope carry-forward", f"scope stayed '{t5['scope']}'", failures)

check("GROUP BY RIDERSHIP_DATE, STATION_NAME" in t6["sql"], "station pair trend SQL", "ranked-station follow-up should become a multi-station trend query", failures)
for station_name in top_stations:
    check(station_name in t6["sql"], f"station pair trend includes {station_name}", f"follow-up SQL should include {station_name}", failures)
check(bool(t6["trend"]), "station pair trend dashboard", "multi-station trend should populate trend data", failures)
check(len(t6["mode"]) == 2, "station pair comparison totals", "multi-station trend dashboard should keep two station totals", failures)
check("these 2 stations" in t6["answer"].lower(), "station pair trend answer", "answer should describe a two-station comparison", failures)
check(t6["scope"] == t5["scope"], "station pair trend scope carry-forward", f"scope stayed '{t6['scope']}'", failures)

check("COUNT(DISTINCT RIDERSHIP_DATE)" in t7["sql"], "dataset count SQL", "dataset count question should switch back to global ridership data", failures)
check(t7["scope"] == "", "dataset count scope reset", "dataset count should clear the prior scoped label", failures)

check("GROUP BY RIDERSHIP_DATE" in t8["sql"], "daily this-year trend SQL", "daily trend for this year should use daily grouping", failures)
check("RIDERSHIP_RAPIDRAIL_OD" not in t8["sql"], "daily this-year ridership dataset", "daily trend for this year should use headline ridership data", failures)
check(bool(t8["trend"]), "daily this-year dashboard", "daily this-year query should return trend data", failures)
check("year-to-date" in t8["scope"].lower(), "daily this-year scope label", f"scope is '{t8['scope']}'", failures)

focus_station = str((t9["mode"][0] if t9["mode"] else {}).get("mode", "")).strip()
check("RIDERSHIP_RAPIDRAIL_OD" in t9["sql"], "busiest station after ridership trend", "station ranking should switch back to station data", failures)
check(bool(focus_station), "busiest station after ridership trend result", "station ranking should return one station", failures)
check(t9["scope"] == t8["scope"], "busiest station after ridership trend scope", f"scope stayed '{t9['scope']}'", failures)

check("RIDERSHIP_RAPIDRAIL_OD" in t10["sql"], "pronoun station trend dataset", "pronoun follow-up should stay on station data", failures)
check(focus_station in t10["sql"], "pronoun station trend focus", f"pronoun follow-up should stay on station '{focus_station}'", failures)
check(bool(t10["trend"]), "pronoun station trend dashboard", "pronoun follow-up should return station trend data", failures)
check(t10["scope"] == t9["scope"], "pronoun station trend scope carry-forward", f"scope stayed '{t10['scope']}'", failures)
check(focus_station.lower() in t10["answer"].lower(), "pronoun station trend answer", "pronoun follow-up answer should mention the carried station", failures)

print("\nBehavior-switch snapshot:")
for idx, turn in enumerate(results, start=1):
    first_mode = (turn["mode"][0] if turn["mode"] else {}).get("mode")
    first_trend = (turn["trend"][0] if turn["trend"] else {})
    print(json.dumps({
        "turn": idx,
        "question": turn["question"],
        "scope": turn["scope"],
        "summary": turn["summary"],
        "firstMode": first_mode,
        "firstTrend": first_trend,
    }, ensure_ascii=False))

if failures:
    print("\nBehavior-switch regression FAILED", file=sys.stderr)
    for item in failures:
        print(f"- {item}", file=sys.stderr)
    sys.exit(1)

print("\nBehavior-switch regression PASSED")
PY

echo "[3/3] Completed"
