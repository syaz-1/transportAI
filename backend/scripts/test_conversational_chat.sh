#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:9000}"
SESSION_ID="${SESSION_ID:-conversational-smoke-$(date +%s)}"

echo "[1/3] Health check"
curl -sS "$BASE_URL/health" | python3.9 -c 'import sys,json; print(json.dumps(json.load(sys.stdin), indent=2))'

echo "[2/3] Running single-session conversational regression"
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
    "hi",
    "can you show me the trend for last month",
    "which mode is the busiest?",
    "show it weekly",
    "what about daily?",
    "which station is the busiest?",
    "show the daily trend for AG07: Masjid Jamek",
    "how many dates are in this dataset?",
    "ok now show the monthly trend for this year",
    "which mode had the lowest passenger trips?",
    "and weekly?",
    "what is the top 3 station",
    "what is the lowest 3 station",
    "what is the top 6 station",
    "what is top 4 station last month",
    "can you show the trend for that 4 station",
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
    render_meta = dashboard.get("renderMeta", {}) or {}
    results.append(
        {
            "question": question,
            "sql": body.get("sql", ""),
            "answer": body.get("answer", ""),
            "scope": str(dashboard.get("scopeLabel", "") or ""),
            "summary": str(dashboard.get("summary", "") or ""),
            "trend": dashboard.get("trendData", []) or [],
            "mode": dashboard.get("modeData", []) or [],
            "show_charts": bool(render_meta.get("showCharts")),
        }
    )

failures: list[str] = []

t1, t2, t3, t4, t5, t6, t7, t8, t9, t10, t11, t12, t13, t14, t15, t16 = results

check(t1["sql"] == "", "smalltalk", "greeting should not generate SQL", failures)
check(t2["trend"], "last-month trend", "trend question should populate dashboard trend data", failures)
check(t2["scope"].lower().startswith("last month"), "last-month scope", f"scope is '{t2['scope']}'", failures)

top_mode = str((t3["mode"][0] if t3["mode"] else {}).get("mode", "")).strip()
check(bool(top_mode), "busiest mode", "mode question should return one top mode", failures)
check(t3["scope"] == t2["scope"], "mode scope carry-forward", f"scope stayed '{t3['scope']}'", failures)
check(t3["show_charts"], "busiest mode chart visibility", "single-result top mode should still expose a chart", failures)

check("TRUNC(RIDERSHIP_DATE, 'IW')" in t4["sql"], "weekly follow-up SQL", "weekly follow-up should use weekly bucket SQL", failures)
check(f"MODE_NAME = '{top_mode}'" in t4["sql"], "weekly focus carry-forward", f"weekly follow-up should stay on mode '{top_mode}'", failures)
check(bool(t4["trend"]), "weekly dashboard", "weekly follow-up should return trend data", failures)
check(t4["scope"] == t2["scope"], "weekly scope carry-forward", f"scope stayed '{t4['scope']}'", failures)

check("GROUP BY RIDERSHIP_DATE" in t5["sql"], "daily follow-up SQL", "daily follow-up should use daily trend SQL", failures)
check(f"MODE_NAME = '{top_mode}'" in t5["sql"], "daily focus carry-forward", f"daily follow-up should stay on mode '{top_mode}'", failures)
check(bool(t5["trend"]), "daily dashboard", "daily follow-up should return trend data", failures)
check(t5["scope"] == t2["scope"], "daily scope carry-forward", f"scope stayed '{t5['scope']}'", failures)

station_name = str((t6["mode"][0] if t6["mode"] else {}).get("mode", "")).strip()
check("RIDERSHIP_RAPIDRAIL_OD" in t6["sql"], "station query path", "station ranking should use OD table", failures)
check(bool(station_name), "busiest station", "station question should return one station result", failures)
check(t6["scope"] == t2["scope"], "station scope carry-forward", f"scope stayed '{t6['scope']}'", failures)
check(t6["show_charts"], "busiest station chart visibility", "single-result busiest station should still expose a chart", failures)

check("AG07: Masjid Jamek" in t7["sql"], "explicit station trend", "explicit station trend should target requested station", failures)
check(bool(t7["trend"]), "station trend dashboard", "station trend should populate trend data", failures)
check(t7["scope"] == t2["scope"], "station trend scope", f"scope stayed '{t7['scope']}'", failures)
check("KJ13: Masjid Jamek" not in t7["summary"], "explicit station trend exact match", "explicit station trend should stay on the exact coded station", failures)

check("COUNT(DISTINCT RIDERSHIP_DATE)" in t8["sql"], "dataset count SQL", "number question should use global date count SQL", failures)
check(t8["scope"] == "", "dataset count scope reset", "dataset-wide count should not inherit a prior scoped label", failures)

check("TRUNC(RIDERSHIP_DATE, 'MM')" in t9["sql"], "monthly trend SQL", "monthly trend question should use month bucket SQL", failures)
check("year-to-date" in t9["scope"].lower(), "monthly trend scope", f"scope is '{t9['scope']}'", failures)
check(bool(t9["trend"]), "monthly dashboard", "monthly trend should populate trend data", failures)

lowest_mode = str((t10["mode"][0] if t10["mode"] else {}).get("mode", "")).strip()
check("ORDER BY RIDERSHIP ASC FETCH FIRST 1 ROWS ONLY" in t10["sql"], "lowest mode SQL", "lowest mode query should rank ascending", failures)
check(bool(lowest_mode), "lowest mode result", "lowest mode question should return one mode", failures)

check("TRUNC(RIDERSHIP_DATE, 'IW')" in t11["sql"], "weekly follow-up after lowest mode", "final follow-up should become weekly trend SQL", failures)
check(f"MODE_NAME = '{lowest_mode}'" in t11["sql"], "final focus carry-forward", f"weekly follow-up should stay on lowest mode '{lowest_mode}'", failures)
check(bool(t11["trend"]), "final dashboard trend", "final follow-up should populate trend data", failures)
check(t11["scope"] == t9["scope"], "final scope carry-forward", f"scope stayed '{t11['scope']}'", failures)

check("RIDERSHIP_RAPIDRAIL_OD" in t12["sql"], "top 3 station query path", "top station ranking should use OD table", failures)
check("FETCH FIRST 3 ROWS ONLY" in t12["sql"], "top 3 station SQL", "top 3 station query should request 3 rows", failures)
check(len(t12["mode"]) == 3, "top 3 station result size", "top 3 station query should return 3 dashboard rows", failures)
check("top 3 stations" in t12["answer"].lower(), "top 3 station answer", "top 3 station answer should mention multiple stations", failures)

check("RIDERSHIP_RAPIDRAIL_OD" in t13["sql"], "lowest 3 station query path", "lowest station ranking should use OD table", failures)
check("FETCH FIRST 3 ROWS ONLY" in t13["sql"], "lowest 3 station SQL", "lowest 3 station query should request 3 rows", failures)
check(len(t13["mode"]) == 3, "lowest 3 station result size", "lowest 3 station query should return 3 dashboard rows", failures)
check("lowest 3 stations" in t13["answer"].lower(), "lowest 3 station answer", "lowest 3 station answer should mention multiple stations", failures)

check(t14["sql"] == "", "top 6 limit SQL", "top 6 request should stop before generating SQL", failures)
check("i can show up to 5 items for now" in t14["answer"].lower(), "top 6 limit answer", "top 6 request should explain the current limit", failures)
check("up to 5 items for now" in t14["summary"].lower(), "top 6 limit summary", "top 6 request should return a matching dashboard summary", failures)

check("FETCH FIRST 4 ROWS ONLY" in t15["sql"], "top 4 station SQL", "top 4 station query should request 4 rows", failures)
check(len(t15["mode"]) == 4, "top 4 station result size", "top 4 station query should return 4 dashboard rows", failures)
check(t15["scope"].lower().startswith("last month"), "top 4 station scope", f"scope is '{t15['scope']}'", failures)

check("GROUP BY RIDERSHIP_DATE, STATION_NAME" in t16["sql"], "station list trend SQL", "station-list follow-up should generate grouped station trend SQL", failures)
check("AG07: Masjid Jamek" in t16["sql"], "station list trend includes first station", "follow-up should include prior ranked stations in SQL", failures)
check("KG18: Bukit Bintang" in t16["sql"], "station list trend includes second station", "follow-up should include prior ranked stations in SQL", failures)
check("KJ13: Masjid Jamek" not in t16["sql"], "station list trend excludes duplicate alias station", "follow-up should not expand to the other Masjid Jamek code", failures)
check("MR06: Bukit Bintang" not in t16["sql"], "station list trend excludes duplicate label station", "follow-up should not expand to the other Bukit Bintang code", failures)
check(bool(t16["trend"]), "station list trend dashboard", "station-list follow-up should return trend data", failures)
check(t16["scope"] == t15["scope"], "station list trend scope carry-forward", f"scope stayed '{t16['scope']}'", failures)
check("these 4 stations" in t16["answer"].lower(), "station list trend answer", "follow-up answer should recognize the ranked station list", failures)

print("\nConversation snapshot:")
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
    print("\nConversational regression FAILED", file=sys.stderr)
    for item in failures:
        print(f"- {item}", file=sys.stderr)
    sys.exit(1)

print("\nConversational regression PASSED")
PY

echo "[3/3] Completed"
