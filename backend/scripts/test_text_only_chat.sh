#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:9000}"
SESSION_ID="${SESSION_ID:-text-only-smoke-$(date +%s)}"

echo "[1/3] Health check"
BASE_URL="$BASE_URL" python3.9 - <<'PY'
import json
import os
import time
import urllib.request

url = os.environ["BASE_URL"].rstrip("/") + "/health"
last_error = None
for _ in range(5):
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            print(json.dumps(json.loads(resp.read().decode("utf-8")), indent=2))
            raise SystemExit(0)
    except Exception as exc:
        last_error = exc
        time.sleep(1)
raise SystemExit(f"Health check failed for {url}: {last_error}")
PY

echo "[2/3] Running text-only chat regression"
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
    "hi",
    "from this period, which is the busiest station",
    "how much history do those station records go back?",
    "remind me what OD means",
    "what is ridership?",
    "what can this app help me with?",
    "what period does the main ridership data cover?",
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
            "show_kpis": bool(render_meta.get("showKpis")),
            "show_charts": bool(render_meta.get("showCharts")),
            "show_insights": bool(render_meta.get("showInsights")),
        }
    )

failures: list[str] = []

t1, t2, t3, t4, t5, t6, t7 = results

check(t1["sql"] == "", "smalltalk no-sql", "greeting should not generate SQL", failures)
check(not t1["trend"] and not t1["mode"], "smalltalk no-visual-data", "greeting should not return chart datasets", failures)
check(t1["render_mode"] in {"", "none"}, "smalltalk render mode", f"render mode is '{t1['render_mode']}'", failures)

check("RIDERSHIP_RAPIDRAIL_OD" in t2["sql"], "station warmup query path", "station ranking should still use OD table", failures)
check(bool(t2["answer"]), "station warmup answer", "station ranking should answer normally before metadata follow-up", failures)

check(t3["sql"] == "", "station coverage no-sql", "coverage follow-up should not run analytics SQL", failures)
check(not t3["trend"] and not t3["mode"], "station coverage no-visual-data", "coverage follow-up should not return chart datasets", failures)
check(t3["render_mode"] == "none", "station coverage render mode", f"render mode is '{t3['render_mode']}'", failures)
check(not t3["show_kpis"] and not t3["show_charts"] and not t3["show_insights"], "station coverage text-only render flags", "coverage follow-up should stay chat-only", failures)
check("station-level rapid rail data currently covers" in t3["answer"].lower(), "station coverage answer wording", "coverage follow-up should resolve to the station dataset", failures)
check(re.search(r"\b\d{2} \w{3} \d{4}\b.*\b\d{2} \w{3} \d{4}\b", t3["answer"]) is not None, "station coverage date range", "coverage answer should include a human-readable date range", failures)

check(t4["sql"] == "", "OD definition no-sql", "definition question should not run analytics SQL", failures)
check(t4["render_mode"] == "none", "OD definition render mode", f"render mode is '{t4['render_mode']}'", failures)
check("origin and destination" in t4["answer"].lower(), "OD definition wording", "definition should explain OD in plain language", failures)

check(t5["sql"] == "", "ridership definition no-sql", "ridership definition should not run analytics SQL", failures)
check(t5["render_mode"] == "none", "ridership definition render mode", f"render mode is '{t5['render_mode']}'", failures)
check("passenger trips" in t5["answer"].lower(), "ridership definition wording", "definition should explain ridership in plain language", failures)

check(t6["sql"] == "", "help no-sql", "help question should not run analytics SQL", failures)
check(t6["render_mode"] == "none", "help render mode", f"render mode is '{t6['render_mode']}'", failures)
check("you can ask me about" in t6["answer"].lower(), "help wording", "help answer should describe app capabilities", failures)

check(t7["sql"] == "", "headline coverage no-sql", "main coverage question should not run analytics SQL", failures)
check(not t7["trend"] and not t7["mode"], "headline coverage no-visual-data", "main coverage question should not return chart datasets", failures)
check(t7["render_mode"] == "none", "headline coverage render mode", f"render mode is '{t7['render_mode']}'", failures)
check(not t7["show_kpis"] and not t7["show_charts"] and not t7["show_insights"], "headline coverage text-only render flags", "main coverage question should stay chat-only", failures)
check("main ridership data currently covers" in t7["answer"].lower(), "headline coverage answer wording", "main coverage answer should describe ridership coverage", failures)
check(re.search(r"\b\d{2} \w{3} \d{4}\b.*\b\d{2} \w{3} \d{4}\b", t7["answer"]) is not None, "headline coverage date range", "main coverage answer should include a human-readable date range", failures)

print("\nText-only snapshot:")
for idx, turn in enumerate(results, start=1):
    print(json.dumps({
        "turn": idx,
        "question": turn["question"],
        "renderMode": turn["render_mode"],
        "summary": turn["summary"],
        "scope": turn["scope"],
        "sql": turn["sql"],
    }, ensure_ascii=False))

if failures:
    print("\nText-only regression FAILED", file=sys.stderr)
    for item in failures:
        print(f"- {item}", file=sys.stderr)
    sys.exit(1)

print("\nText-only regression PASSED")
PY

echo "[3/3] Completed"
