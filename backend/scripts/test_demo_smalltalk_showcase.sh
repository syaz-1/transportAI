#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:9000}"
SESSION_ID_A="${SESSION_ID_A:-demo-smalltalk-a-$(date +%s)}"
SESSION_ID_B="${SESSION_ID_B:-demo-smalltalk-b-$(date +%s)}"

echo "[1/3] Health check"
curl -sS "$BASE_URL/health" | python3.9 -c 'import sys,json; print(json.dumps(json.load(sys.stdin), indent=2))'

echo "[2/3] Validating Use Case 1 With Smalltalk In Between"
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
    "hello there",
    "show monthly trend for last month",
    "thanks so much",
    "which mode is the busiest?",
    "show it weekly",
    "good afternoon",
    "what is lrt?",
    "which station is the busiest?",
    "hiya team",
    "remind me what OD means",
    "show trend for it",
    "how much history do those station records go back?",
    "good to see you",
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
            "intent": str(body.get("intentFamily", "") or "").strip().lower(),
            "summary": str(dashboard.get("summary", "") or ""),
            "scope": str(dashboard.get("scopeLabel", "") or ""),
            "trend": dashboard.get("trendData", []) or [],
            "mode": dashboard.get("modeData", []) or [],
            "render_mode": str(render_meta.get("mode", "") or ""),
            "show_charts": bool(render_meta.get("showCharts")),
        }
    )

failures: list[str] = []
t1, t2, t3, t4, t5, t6, t7, t8, t9, t10, t11, t12, t13, t14, t15, t16 = results

top_mode = str((t5["mode"][0] if t5["mode"] else {}).get("mode", "")).strip()
focus_station = str((t9["mode"][0] if t9["mode"] else {}).get("mode", "")).strip()
coverage_station = str((t15["mode"][0] if t15["mode"] else {}).get("mode", "")).strip()

check(t1["sql"] == "", "ridership definition text-only", "definition should not generate SQL", failures)
check("passenger trips" in t1["answer"].lower(), "ridership definition wording", "definition should explain ridership in plain language", failures)

check(t2["intent"] == "smalltalk", "smalltalk intent after definition", f"intent family is '{t2['intent']}'", failures)
check(t2["sql"] == "" and not t2["trend"] and not t2["mode"], "smalltalk no analytics after definition", "smalltalk should stay chat-only", failures)
check(t2["render_mode"] == "none", "smalltalk render mode after definition", f"render mode is '{t2['render_mode']}'", failures)

check(bool(t3["trend"]), "monthly trend chart after smalltalk", "trend question should still return chart data", failures)
check(t3["render_mode"] == "trend", "monthly trend render mode after smalltalk", f"render mode is '{t3['render_mode']}'", failures)

check(t4["intent"] == "smalltalk", "smalltalk intent after first chart", f"intent family is '{t4['intent']}'", failures)
check(t4["sql"] == "" and not t4["trend"] and not t4["mode"], "smalltalk no analytics after first chart", "smalltalk should not create visual data", failures)

check(bool(top_mode), "busiest mode result after smalltalk", "mode question should return one top mode", failures)
check(t5["scope"] == t3["scope"], "busiest mode scope carry-forward after smalltalk", f"scope stayed '{t5['scope']}'", failures)

check("TRUNC(RIDERSHIP_DATE, 'IW')" in t6["sql"], "weekly follow-up SQL after smalltalk", "weekly follow-up should stay on the prior mode", failures)
check(f"MODE_NAME = '{top_mode}'" in t6["sql"], "weekly follow-up mode carry-forward after smalltalk", f"weekly follow-up should stay on mode '{top_mode}'", failures)

check(t7["intent"] == "smalltalk", "smalltalk intent before definitions", f"intent family is '{t7['intent']}'", failures)
check(t7["render_mode"] == "none", "smalltalk render mode before definitions", f"render mode is '{t7['render_mode']}'", failures)

check(t8["sql"] == "", "LRT definition text-only", "definition should not generate SQL", failures)
check("light rail transit" in t8["answer"].lower(), "LRT definition wording", "definition should explain LRT plainly", failures)

check("RIDERSHIP_RAPIDRAIL_OD" in t9["sql"], "station query path after definitions", "station question should switch to OD-backed station data", failures)
check(bool(focus_station), "station result after definitions", "station question should return one station", failures)

check(t10["intent"] == "smalltalk", "smalltalk intent before OD clarification", f"intent family is '{t10['intent']}'", failures)
check(t10["render_mode"] == "none", "smalltalk render mode before OD clarification", f"render mode is '{t10['render_mode']}'", failures)

check(t11["sql"] == "", "OD definition text-only after smalltalk", "OD definition should not generate SQL", failures)
check("origin and destination" in t11["answer"].lower(), "OD definition wording after smalltalk", "definition should explain OD plainly", failures)

check("RIDERSHIP_RAPIDRAIL_OD" in t12["sql"], "station trend SQL after smalltalk", "follow-up trend should stay on station data", failures)
check(focus_station in t12["sql"], "station trend carry-forward after smalltalk", f"follow-up trend should stay on station '{focus_station}'", failures)

check(t13["sql"] == "", "station coverage text-only", "coverage answer should not generate SQL", failures)
check(re.search(r"\b\d{2} \w{3} \d{4}\b.*\b\d{2} \w{3} \d{4}\b", t13["answer"]) is not None, "station coverage date range", "coverage answer should include readable dates", failures)

check(t14["intent"] == "smalltalk", "smalltalk intent before scoped station follow-up", f"intent family is '{t14['intent']}'", failures)
check(t14["render_mode"] == "none", "smalltalk render mode before scoped station follow-up", f"render mode is '{t14['render_mode']}'", failures)

check("RIDERSHIP_RAPIDRAIL_OD" in t15["sql"], "from this period station SQL after smalltalk", "follow-up should use the carried coverage period for station analytics", failures)
check(bool(coverage_station), "from this period station result after smalltalk", "follow-up should return one station", failures)
check(t15["scope"] == t13["scope"], "from this period scope carry-forward after smalltalk", f"scope stayed '{t15['scope']}'", failures)

check("GROUP BY RIDERSHIP_DATE" in t16["sql"], "daily station trend SQL after smalltalk", "daily trend should stay on the most recent station", failures)
check(coverage_station in t16["sql"], "daily station trend carry-forward after smalltalk", f"daily trend should stay on station '{coverage_station}'", failures)
check(bool(t16["trend"]), "daily station trend chart after smalltalk", "daily trend should return chart data", failures)

if failures:
    print("\nUse Case 1 smalltalk validation FAILED", file=sys.stderr)
    for item in failures:
        print(f"- {item}", file=sys.stderr)
    sys.exit(1)

print("\nUse Case 1 smalltalk validation PASSED")
PY

echo "[3/3] Validating Use Case 2 With Smalltalk In Between"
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
    "hello there",
    "does it move in the same direction as overall rail usage?",
    "thanks so much",
    "which stations explain the March increase?",
    "good to see you",
    "which top stations are most correlated with overall rail trend this year?",
    "show the trend for AG07: Masjid Jamek",
    "hiya team",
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
    render_meta = dashboard.get("renderMeta", {}) or {}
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
            "render_mode": str(render_meta.get("mode", "") or ""),
            "chart_meta": dashboard.get("chartMeta", {}) or {},
        }
    )

failures: list[str] = []
t1, t2, t3, t4, t5, t6, t7, t8, t9, t10 = results

station_name = str((t1["mode"][0] if t1["mode"] else {}).get("mode", "")).strip()

check(bool(station_name), "relationship warmup station", "first turn should return one station", failures)

check(t2["intent"] == "smalltalk", "smalltalk intent after warmup station", f"intent family is '{t2['intent']}'", failures)
check(t2["render_mode"] == "none", "smalltalk render mode after warmup station", f"render mode is '{t2['render_mode']}'", failures)

check(bool(t3["trend"]) and len(t3["mode"]) == 2, "same-direction comparison after smalltalk", "same-direction answer should return comparison data", failures)
check("Indexed Trend Comparison" == t3["chart_meta"].get("trendTitle"), "same-direction chart title after smalltalk", "comparison chart should be labeled clearly", failures)
check(station_name in str(t3["trend"][0]), "same-direction station carry-forward after smalltalk", f"comparison should stay on station '{station_name}'", failures)

check(t4["intent"] == "smalltalk", "smalltalk intent after same-direction", f"intent family is '{t4['intent']}'", failures)
check(t4["render_mode"] == "none", "smalltalk render mode after same-direction", f"render mode is '{t4['render_mode']}'", failures)

check(len(t5["mode"]) >= 3, "driver ranking output after smalltalk", "driver question should return multiple contributing stations", failures)

check(t6["intent"] == "smalltalk", "smalltalk intent after drivers", f"intent family is '{t6['intent']}'", failures)
check(t6["render_mode"] == "none", "smalltalk render mode after drivers", f"render mode is '{t6['render_mode']}'", failures)

check("Correlation x100" == t7["chart_meta"].get("comparisonValueName"), "correlation metric label after smalltalk", "correlation ranking should label the score clearly", failures)
check(bool(t7["trend"]), "correlation trend output after smalltalk", "correlation ranking should include trend comparison lines", failures)

check("AG07: Masjid Jamek" in t8["sql"], "explicit station trend reset", "explicit station trend should refresh a known station focus before the final comparison", failures)
check(bool(t8["trend"]), "explicit station trend output", "explicit station trend should return chart data", failures)

check(t9["intent"] == "smalltalk", "smalltalk intent before final comparison", f"intent family is '{t9['intent']}'", failures)
check(t9["render_mode"] == "none", "smalltalk render mode before final comparison", f"render mode is '{t9['render_mode']}'", failures)

check("overall ridership" in t10["answer"].lower(), "overall ridership wording after smalltalk", "final answer should clearly reference overall ridership", failures)
check(bool(t10["trend"]), "overall ridership comparison output after smalltalk", "final comparison should return trend data", failures)
check("AG07: Masjid Jamek" in str(t10["trend"][0]), "relationship station carry-forward after smalltalk", "final comparison should stay on AG07: Masjid Jamek", failures)

if failures:
    print("\nUse Case 2 smalltalk validation FAILED", file=sys.stderr)
    for item in failures:
        print(f"- {item}", file=sys.stderr)
    sys.exit(1)

print("\nUse Case 2 smalltalk validation PASSED")
PY
