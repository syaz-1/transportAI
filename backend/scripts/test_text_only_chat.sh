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

GIBBERISH_SEQUENCE = [
    "show monthly trend for last month",
    "edawdsa",
    "which mode is the busiest?",
]

CASUAL_SMALLTALK_QUESTIONS = [
    "whats up\nbut i am lazy",
    "but i am lazy",
]

UNKNOWN_NONSENSE_QUESTIONS = [
    "21312e",
    "asdqweerdq",
    "21312e asdqweerdq",
    "banana cloud sleeps under radio",
    "wobble maybe carpet sings loudly",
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


def has_clarification_language(answer: str) -> bool:
    lower = (answer or "").lower()
    return any(
        token in lower
        for token in [
            "rephrase",
            "did not catch",
            "didn't catch",
            "not sure what you meant",
            "not sure what you mean",
            "could not make sense",
            "couldn't make sense",
            "didn't quite catch",
            "unclear",
            "gibberish",
            "random string",
        ]
    )


def has_transport_steer(answer: str) -> bool:
    lower = (answer or "").lower()
    return any(
        token in lower
        for token in [
            "transport",
            "trend",
            "mode",
            "station",
            "coverage",
            "ridership",
            "passenger-trip",
            "passenger trip",
        ]
    )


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

gibberish_results = []
gibberish_session_id = f"{SESSION_ID}-gibberish"
for question in GIBBERISH_SEQUENCE:
    body = post(question, gibberish_session_id)
    gibberish_session_id = body.get("session_id", gibberish_session_id)
    dashboard = body.get("dashboard", {}) or {}
    render_meta = dashboard.get("renderMeta", {}) or {}
    gibberish_results.append(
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
            "intent": str(body.get("intentFamily", "") or "").strip().lower(),
        }
    )

casual_results = []
casual_session_id = f"{SESSION_ID}-casual"
for question in CASUAL_SMALLTALK_QUESTIONS:
    body = post(question, casual_session_id)
    casual_session_id = body.get("session_id", casual_session_id)
    dashboard = body.get("dashboard", {}) or {}
    render_meta = dashboard.get("renderMeta", {}) or {}
    casual_results.append(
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
            "intent": str(body.get("intentFamily", "") or "").strip().lower(),
            "suggestions": body.get("suggestions", []) or [],
        }
    )

unknown_results = []
unknown_session_id = f"{SESSION_ID}-unknown"
for question in UNKNOWN_NONSENSE_QUESTIONS:
    body = post(question, unknown_session_id)
    unknown_session_id = body.get("session_id", unknown_session_id)
    dashboard = body.get("dashboard", {}) or {}
    render_meta = dashboard.get("renderMeta", {}) or {}
    unknown_results.append(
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
            "intent": str(body.get("intentFamily", "") or "").strip().lower(),
        }
    )

failures: list[str] = []

t1, t2, t3, t4, t5, t6, t7 = results
g1, g2, g3 = gibberish_results
c1, c2 = casual_results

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

check(bool(g1["trend"]), "gibberish warmup trend output", "warmup analytics turn should still return chart data", failures)
check("last month" in g1["scope"].lower(), "gibberish warmup scope", f"scope is '{g1['scope']}'", failures)

check(g2["sql"] == "", "gibberish no-sql", "unclear input should not generate SQL", failures)
check(not g2["trend"] and not g2["mode"], "gibberish no-visual-data", "unclear input should not return chart datasets", failures)
check(g2["render_mode"] == "none", "gibberish render mode", f"render mode is '{g2['render_mode']}'", failures)
check(g2["intent"] in {"unknown", ""}, "gibberish intent family", f"intent family is '{g2['intent']}'", failures)
check(has_clarification_language(g2["answer"]), "gibberish wording", "unclear input should ask the user to rephrase naturally", failures)
check(has_transport_steer(g2["answer"]), "gibberish steer-back", "unclear input should still steer back to transport use cases", failures)

check(len(g3["mode"]) == 1, "post-gibberish busiest mode output", "follow-up analytics turn should still return one top mode", failures)
check(g3["scope"] == g1["scope"], "post-gibberish scope carry-forward", f"scope stayed '{g3['scope']}'", failures)
check("DATE '2026-02-01'" in g3["sql"] and "DATE '2026-02-28'" in g3["sql"], "post-gibberish scope SQL carry-forward", "follow-up SQL should keep the last-month date window", failures)

for idx, casual in enumerate((c1, c2), start=1):
    label_prefix = f"casual smalltalk {idx}"
    check(casual["sql"] == "", f"{label_prefix} no-sql", "casual chat should not generate SQL", failures)
    check(not casual["trend"] and not casual["mode"], f"{label_prefix} no-visual-data", "casual chat should not return chart datasets", failures)
    check(casual["render_mode"] == "none", f"{label_prefix} render mode", f"render mode is '{casual['render_mode']}'", failures)
    check(casual["intent"] == "smalltalk", f"{label_prefix} intent family", f"intent family is '{casual['intent']}'", failures)
    check(bool(casual["suggestions"]), f"{label_prefix} suggestions", "casual chat should still steer back with suggestions", failures)
    check(
        any(token in casual["answer"].lower() for token in ["transport", "trend", "mode", "station", "coverage", "ridership"]),
        f"{label_prefix} steer-back wording",
        "casual chat should gently steer back to the app domain",
        failures,
    )

for idx, unknown in enumerate(unknown_results, start=1):
    label_prefix = f"unknown nonsense {idx}"
    check(unknown["sql"] == "", f"{label_prefix} no-sql", "nonsense input should not generate SQL", failures)
    check(not unknown["trend"] and not unknown["mode"], f"{label_prefix} no-visual-data", "nonsense input should not return chart datasets", failures)
    check(unknown["render_mode"] == "none", f"{label_prefix} render mode", f"render mode is '{unknown['render_mode']}'", failures)
    check(unknown["intent"] == "unknown", f"{label_prefix} intent family", f"intent family is '{unknown['intent']}'", failures)
    check(
        has_clarification_language(unknown["answer"]),
        f"{label_prefix} wording",
        "nonsense input should ask the user to rephrase naturally",
        failures,
    )
    check(
        has_transport_steer(unknown["answer"]),
        f"{label_prefix} steer-back wording",
        "nonsense input should still steer back to transport use cases",
        failures,
    )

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

print("\nGibberish recovery snapshot:")
for idx, turn in enumerate(gibberish_results, start=1):
    print(json.dumps({
        "turn": idx,
        "question": turn["question"],
        "intent": turn["intent"],
        "renderMode": turn["render_mode"],
        "scope": turn["scope"],
        "sql": turn["sql"],
    }, ensure_ascii=False))

print("\nCasual smalltalk snapshot:")
for idx, turn in enumerate(casual_results, start=1):
    print(json.dumps({
        "turn": idx,
        "question": turn["question"],
        "intent": turn["intent"],
        "renderMode": turn["render_mode"],
        "answer": turn["answer"],
        "sql": turn["sql"],
    }, ensure_ascii=False))

print("\nUnknown nonsense snapshot:")
for idx, turn in enumerate(unknown_results, start=1):
    print(json.dumps({
        "turn": idx,
        "question": turn["question"],
        "intent": turn["intent"],
        "renderMode": turn["render_mode"],
        "answer": turn["answer"],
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
