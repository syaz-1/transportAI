#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:9000}"
SESSION_ID="${SESSION_ID:-mixed-context-smoke-$(date +%s)}"

echo "[1/3] Health check"
curl -sS "$BASE_URL/health" | python3.9 -c 'import sys,json; print(json.dumps(json.load(sys.stdin), indent=2))'

echo "[2/3] Running mixed text-only and dashboard context regression"
BASE_URL="$BASE_URL" SESSION_ID="$SESSION_ID" python3.9 - <<'PY'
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
    "show monthly trend for last month",
    "which mode is the busiest?",
    "what is ridership?",
    "show it weekly",
    "what can this app help me with?",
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
        }
    )

failures: list[str] = []

t1, t2, t3, t4, t5, t6, t7, t8, t9, t10, t11 = results

check("TRUNC(RIDERSHIP_DATE, 'MM')" in t1["sql"], "initial monthly trend SQL", "first turn should build a monthly trend query", failures)
check(bool(t1["trend"]), "initial monthly trend dashboard", "first turn should populate trend data", failures)
check(t1["scope"].lower().startswith("last month"), "initial monthly trend scope", f"scope is '{t1['scope']}'", failures)

top_mode = str((t2["mode"][0] if t2["mode"] else {}).get("mode", "")).strip()
check(bool(top_mode), "busiest mode result", "busiest mode should return one mode item", failures)
check(t2["scope"] == t1["scope"], "busiest mode scope carry-forward", f"scope stayed '{t2['scope']}'", failures)

check(t3["sql"] == "", "ridership definition no-sql", "definition question should not generate SQL", failures)
check(t3["render_mode"] == "none", "ridership definition render mode", f"render mode is '{t3['render_mode']}'", failures)
check("passenger trips" in t3["answer"].lower(), "ridership definition wording", "definition should explain ridership in plain language", failures)

check("TRUNC(RIDERSHIP_DATE, 'IW')" in t4["sql"], "weekly follow-up after text-only SQL", "weekly follow-up should stay analytical after a text-only turn", failures)
check(f"MODE_NAME = '{top_mode}'" in t4["sql"], "weekly follow-up after text-only focus", f"weekly follow-up should stay on mode '{top_mode}'", failures)
check(bool(t4["trend"]), "weekly follow-up after text-only dashboard", "weekly follow-up should return trend data", failures)
check(t4["scope"] == t2["scope"], "weekly follow-up after text-only scope", f"scope stayed '{t4['scope']}'", failures)

check(t5["sql"] == "", "help no-sql", "help question should not generate SQL", failures)
check(t5["render_mode"] == "none", "help render mode", f"render mode is '{t5['render_mode']}'", failures)
check("you can ask me about" in t5["answer"].lower(), "help wording", "help answer should describe app capabilities", failures)

focus_station = str((t6["mode"][0] if t6["mode"] else {}).get("mode", "")).strip()
check("RIDERSHIP_RAPIDRAIL_OD" in t6["sql"], "station ranking SQL", "station ranking should use the OD table", failures)
check(bool(focus_station), "station ranking result", "station ranking should return one station item", failures)
check(t6["scope"] == t4["scope"], "station ranking scope after help", f"scope stayed '{t6['scope']}'", failures)

check(t7["sql"] == "", "OD definition no-sql", "OD definition should not generate SQL", failures)
check(t7["render_mode"] == "none", "OD definition render mode", f"render mode is '{t7['render_mode']}'", failures)
check("origin and destination" in t7["answer"].lower(), "OD definition wording", "OD answer should explain the term in plain language", failures)

check("RIDERSHIP_RAPIDRAIL_OD" in t8["sql"], "station trend after text-only dataset", "trend follow-up should stay on station data after a text-only turn", failures)
check(focus_station in t8["sql"], "station trend after text-only focus", f"trend follow-up should stay on station '{focus_station}'", failures)
check(bool(t8["trend"]), "station trend after text-only dashboard", "trend follow-up should return station trend data", failures)
check(t8["scope"] == t6["scope"], "station trend after text-only scope", f"scope stayed '{t8['scope']}'", failures)

check(t9["sql"] == "", "station coverage no-sql", "station coverage should not generate SQL", failures)
check(t9["render_mode"] == "none", "station coverage render mode", f"render mode is '{t9['render_mode']}'", failures)
check("station-level rapid rail data currently covers" in t9["answer"].lower(), "station coverage wording", "coverage answer should describe the station data range", failures)
check(re.search(r"\b\d{2} \w{3} \d{4}\b.*\b\d{2} \w{3} \d{4}\b", t9["answer"]) is not None, "station coverage date range", "coverage answer should include a human-readable date range", failures)

coverage_station = str((t10["mode"][0] if t10["mode"] else {}).get("mode", "")).strip()
check("RIDERSHIP_RAPIDRAIL_OD" in t10["sql"], "from this period station SQL", "follow-up should use station analytics for the covered period", failures)
check(bool(coverage_station), "from this period station result", "follow-up should return one busiest station", failures)
check(t10["scope"] == t9["scope"], "from this period scope carry-forward", f"scope stayed '{t10['scope']}'", failures)

check("GROUP BY RIDERSHIP_DATE" in t11["sql"], "daily station trend after coverage SQL", "daily trend follow-up should remain on the newly selected station", failures)
check(coverage_station in t11["sql"], "daily station trend after coverage focus", f"daily trend follow-up should stay on station '{coverage_station}'", failures)
check(bool(t11["trend"]), "daily station trend after coverage dashboard", "daily trend follow-up should return station trend data", failures)
check(t11["scope"] == t10["scope"], "daily station trend after coverage scope", f"scope stayed '{t11['scope']}'", failures)

print("\nMixed-context snapshot:")
for idx, turn in enumerate(results, start=1):
    first_mode = (turn["mode"][0] if turn["mode"] else {}).get("mode")
    first_trend = (turn["trend"][0] if turn["trend"] else {})
    print(json.dumps({
        "turn": idx,
        "question": turn["question"],
        "renderMode": turn["render_mode"],
        "scope": turn["scope"],
        "summary": turn["summary"],
        "firstMode": first_mode,
        "firstTrend": first_trend,
    }, ensure_ascii=False))

if failures:
    print("\nMixed-context regression FAILED", file=sys.stderr)
    for item in failures:
        print(f"- {item}", file=sys.stderr)
    sys.exit(1)

print("\nMixed-context regression PASSED")
PY

echo "[3/3] Completed"
