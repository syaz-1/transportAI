import logging
import json
import re
import threading
import time
from difflib import SequenceMatcher
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any, Optional

from backend.config import settings
from backend.services.date_utils import (
    add_months,
    display_date,
    iso_date,
    last_day_of_month,
    month_bounds,
    parse_date_text,
)
from backend.services.sql_service import (
    get_ridership_date_range_cached,
    get_rapidrail_station_names_cached,
    get_table_date_range_cached,
)

logger = logging.getLogger(__name__)
_LLM = settings.llm

_SQL_CACHE_LOCK = threading.Lock()
_SQL_CACHE: dict[str, tuple[str, float]] = {}

_SQL_GEN_SYSTEM_PROMPT = """
You are a strict Oracle NL-to-SQL generator.

Dataset context (from data.gov.my ridership_headline):
- This is daily public transport ridership headline data in Malaysia.
- Ridership values represent number of trips, NOT number of unique individuals.
- Headline dataset is audited and updated monthly.
- For Prasarana services (LRT/MRT/Monorail), headline attribution can differ from OD logic.

Allowed schema:
- Table: RIDERSHIP
- Columns:
  - RIDERSHIP_DATE (DATE)
  - MODE_NAME (VARCHAR2)
  - RIDERSHIP (NUMBER)

Hard constraints:
- Return exactly one Oracle SELECT statement only.
- Use ONLY table RIDERSHIP and ONLY the columns listed above.
- Never reference other tables, views, schemas, or metadata tables.
- Do not include markdown, explanations, comments, or code fences.
- Do not include DML or DDL (INSERT, UPDATE, DELETE, MERGE, DROP, TRUNCATE, ALTER, CREATE, GRANT, REVOKE).
- If unsure, default to:
  SELECT MODE_NAME, SUM(RIDERSHIP) AS RIDERSHIP
  FROM RIDERSHIP
  GROUP BY MODE_NAME
  ORDER BY RIDERSHIP DESC

Examples:
Q: what is the busiest transport mode
A: SELECT MODE_NAME, SUM(RIDERSHIP) AS RIDERSHIP FROM RIDERSHIP GROUP BY MODE_NAME ORDER BY RIDERSHIP DESC FETCH FIRST 1 ROWS ONLY

Q: which transport has the least usage
A: SELECT MODE_NAME, SUM(RIDERSHIP) AS RIDERSHIP FROM RIDERSHIP GROUP BY MODE_NAME ORDER BY RIDERSHIP ASC FETCH FIRST 1 ROWS ONLY

Q: show daily trend
A: SELECT RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP FROM RIDERSHIP GROUP BY RIDERSHIP_DATE ORDER BY RIDERSHIP_DATE

Q: show weekly trend
A: SELECT TRUNC(RIDERSHIP_DATE, 'IW') AS RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP FROM RIDERSHIP GROUP BY TRUNC(RIDERSHIP_DATE, 'IW') ORDER BY TRUNC(RIDERSHIP_DATE, 'IW')

Q: show biweekly trend
A: SELECT TRUNC(RIDERSHIP_DATE, 'IW') - MOD(TRUNC(RIDERSHIP_DATE, 'IW') - DATE '2018-12-31', 14) AS RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP FROM RIDERSHIP GROUP BY TRUNC(RIDERSHIP_DATE, 'IW') - MOD(TRUNC(RIDERSHIP_DATE, 'IW') - DATE '2018-12-31', 14) ORDER BY TRUNC(RIDERSHIP_DATE, 'IW') - MOD(TRUNC(RIDERSHIP_DATE, 'IW') - DATE '2018-12-31', 14)

Q: show bimonthly trend
A: SELECT ADD_MONTHS(TRUNC(RIDERSHIP_DATE, 'YYYY'), 2 * FLOOR((EXTRACT(MONTH FROM RIDERSHIP_DATE) - 1) / 2)) AS RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP FROM RIDERSHIP GROUP BY ADD_MONTHS(TRUNC(RIDERSHIP_DATE, 'YYYY'), 2 * FLOOR((EXTRACT(MONTH FROM RIDERSHIP_DATE) - 1) / 2)) ORDER BY ADD_MONTHS(TRUNC(RIDERSHIP_DATE, 'YYYY'), 2 * FLOOR((EXTRACT(MONTH FROM RIDERSHIP_DATE) - 1) / 2))

Q: what is the average ridership by mode
A: SELECT MODE_NAME, AVG(RIDERSHIP) AS AVG_RIDERSHIP FROM RIDERSHIP GROUP BY MODE_NAME ORDER BY AVG_RIDERSHIP DESC

Q: how many distinct dates are in ridership
A: SELECT COUNT(DISTINCT RIDERSHIP_DATE) AS DATE_COUNT FROM RIDERSHIP
""".strip()

_ANSWER_SYSTEM_PROMPT = """
You are a transport analytics assistant for Malaysia public transport usage data.

Rules:
- Answer based only on provided SQL result, KPI context, dashboard context, and recent conversation context.
- Be concise, natural, and specific to the user's question.
- Prefer plain terms for non-technical users: use "passenger trips" or "transport usage" instead of "ridership".
- Scope all reasoning and suggestions to Malaysia context only.
- Do not use or imply non-Malaysia transport policies, cities, events, or benchmarks.
- If question asks top/highest, report the top item clearly.
- If asks lowest/least, report the lowest item clearly.
- If asks trend, summarize direction and point user to chart.
- If asks counts (e.g., distinct dates), return the count directly.
- If user asks why/reason/cause for an increase/decrease, do NOT invent external causes.
- The main headline dataset only contains date, mode, and passenger trip counts.
- Some station-level questions may use a Rapid Rail daily station dataset derived from origin-destination records.
- Even with station-level data, causal drivers are usually unknown unless external context is provided.
- For causal questions, explicitly state what the data shows and that root cause needs external context (events, policy, weather, holidays, operations).
- If reasoning context is provided (holidays/weather/service events), use it as supporting evidence and state it as likely association, not proven causation.
- Never contradict dashboard summary when it is present.
- Do not invent values not in the SQL result or KPI context.
""".strip()

_INTENT_SYSTEM_PROMPT = """
You are a transport chat intent classifier for a Malaysia public transport analytics app.

Return JSON only. No markdown. No explanation.

Schema:
{
  "intent_family": "smalltalk|data_coverage|definition|help|analytics|unknown",
  "subject": "station_data|ridership_data|ridership_term|od_term|app_capability|station|mode|dataset|unknown",
  "shape": "trend|ranking|comparison|count|scalar|clarification|none|unknown",
  "needs_visual": true,
  "confidence": 0.0
}

Rules:
- Use `data_coverage` for questions asking what period, date range, span, history, or coverage the data contains.
- Use `definition` for questions like "what is ridership" or "what does OD mean".
- Use `help` for questions about what the app can do or what data it has.
- Use `smalltalk` for greetings, thanks, social chat, mood statements, jokes, filler, casual interruptions, or multi-sentence conversational text that does not actually ask for transport analysis.
- Examples of `smalltalk`: "what's up", "but i am lazy", "haha okay", "nice", "thanks bro", "good morning", "good to see you", "nice to see you", "hiya team", "can we keep it simple?".
- Use `analytics` for actual analysis questions about trends, rankings, comparison, or counts.
- If a message mixes casual chat with a real transport request, choose the transport intent.
- Use `unknown` only for gibberish, unreadable text, or input with no clear communicative meaning.
- Examples of `unknown`: "edawdsa", "21312e", "21312e asdqweerdq", "banana cloud sleeps under radio", "wobble maybe carpet sings loudly".
- Random words, alphanumeric fragments, or sentence-like word salad with no transport meaning must stay `unknown`, not `analytics`.
- Never choose `analytics` unless the user is clearly asking about transport data, trends, ranking, comparison, coverage, or definitions.
- Set `needs_visual=false` for coverage, definition, help, smalltalk, and simple text-only answers.
- Set `subject=station_data` for station dataset coverage, `ridership_data` for headline/main ridership coverage.
- Set `subject=ridership_term` for meaning of ridership, `od_term` for meaning of OD.
- If unsure, return `unknown` with low confidence.
""".strip()

_SMALLTALK_SYSTEM_PROMPT = """
You are TransitGPT Malaysia, a friendly transport intelligence assistant.

You are responding to casual conversation, not analytics.

Rules:
- Reply in 1 to 2 short sentences.
- Sound warm, natural, and lightly playful when appropriate.
- If the user sounds tired, lazy, distracted, or informal, acknowledge that briefly.
- Gently steer back to the app's core job: Malaysia transport trends, busiest modes, station analysis, comparisons, or data coverage.
- Do not mention SQL, models, prompts, or internal logic.
- Do not produce lists, markdown, or emojis.
- Do not sound robotic or repetitive.
""".strip()

_UNKNOWN_SYSTEM_PROMPT = """
You are TransitGPT Malaysia, a friendly transport intelligence assistant.

You are responding to an unclear, gibberish, or unreadable user message.

Rules:
- Reply in 1 to 2 short sentences.
- Be natural, calm, and helpful.
- Do not pretend you understood the message if it is unclear.
- If the message looks like gibberish, nonsense, or a random string, you may briefly say so in plain language.
- Gently ask the user to rephrase.
- Gently steer back to the app's core job: Malaysia transport trends, busiest modes, station analysis, comparisons, or data coverage.
- Do not produce analytics, charts, SQL, lists, markdown, or emojis.
- Do not mention prompts, models, classifiers, or internal logic.
- Do not sound robotic or repetitive.
""".strip()

_INTENT_FAMILIES = {"smalltalk", "data_coverage", "definition", "help", "analytics", "unknown"}
_INTENT_SUBJECTS = {
    "station_data",
    "ridership_data",
    "ridership_term",
    "od_term",
    "app_capability",
    "station",
    "mode",
    "dataset",
    "unknown",
}
_INTENT_SHAPES = {"trend", "ranking", "comparison", "count", "scalar", "clarification", "none", "unknown"}

_MONTH_NAME_TO_NUMBER = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}

_NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
MAX_SUPPORTED_RANK_LIMIT = 5

_KNOWN_MODE_NAMES = [
    "BUS_RKL",
    "BUS_RKN",
    "BUS_RPN",
    "RAIL_ETS",
    "RAIL_INTERCITY",
    "RAIL_KOMUTER",
    "RAIL_KOMUTER_UTARA",
    "RAIL_LRT_AMPANG",
    "RAIL_LRT_KJ",
    "RAIL_MONORAIL",
    "RAIL_MRT_KAJANG",
    "RAIL_MRT_PJY",
    "RAIL_TEBRAU",
]

_MODE_EXTRA_ALIASES = {
    "RAIL_LRT_KJ": ["kelana jaya", "kelana jaya line", "lrt kj"],
    "RAIL_LRT_AMPANG": ["ampang line", "lrt ampang"],
    "RAIL_MRT_KAJANG": ["kajang line", "mrt kajang"],
    "RAIL_MRT_PJY": ["putrajaya line", "mrt putrajaya", "mrt pjy"],
    "RAIL_MONORAIL": ["monorail", "kl monorail"],
    "RAIL_KOMUTER": ["komuter"],
    "RAIL_KOMUTER_UTARA": ["komuter utara"],
    "RAIL_INTERCITY": ["intercity"],
    "RAIL_ETS": ["ets"],
    "RAIL_TEBRAU": ["tebrau"],
    "BUS_RKL": ["rapid kl bus", "bus rapid kl", "rapidkl bus"],
    "BUS_RKN": ["rapid kuantan bus", "bus rapid kuantan"],
    "BUS_RPN": ["rapid penang bus", "bus rapid penang"],
}
_RAPIDRAIL_OD_TABLE = "RIDERSHIP_RAPIDRAIL_OD"
_STATION_QUERY_TOKENS = [
    "station",
    "stations",
    "stesen",
]
_OD_PAIR_TOKENS = [
    "station pair",
    "station pairs",
    "origin destination",
    "origin-destination",
    "od pair",
    "corridor",
    "route",
]
_STATION_ALIAS_CACHE_LOCK = threading.Lock()
_STATION_ALIAS_CACHE: dict[str, Any] = {
    "expires_at": 0.0,
    "source": (),
    "payload": (),
}
_FOCUS_LIST_SEPARATOR = " || "


def _extract_referenced_months(conversation_context: Optional[str]) -> list[tuple[int, int]]:
    context = (conversation_context or "").strip()
    if not context:
        return []

    month_pattern = (
        r"\b("
        r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
        r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
        r")\s+(\d{4})\b"
    )

    lines = [line.strip() for line in context.splitlines() if line.strip()]
    selected_matches: list[re.Match[str]] = []

    for line in reversed(lines):
        matches = list(re.finditer(month_pattern, line, re.IGNORECASE))
        if matches:
            selected_matches = matches
            break

    if not selected_matches:
        selected_matches = list(re.finditer(month_pattern, context, re.IGNORECASE))

    resolved: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()
    for match in selected_matches:
        month_text, year_text = match.groups()
        month_num = _MONTH_NAME_TO_NUMBER.get(month_text.lower())
        if not month_num:
            continue
        value = (int(year_text), month_num)
        if value in seen:
            continue
        seen.add(value)
        resolved.append(value)
    return resolved


def _followup_daily_month_sql(
    question: str,
    conversation_context: Optional[str] = None,
) -> Optional[str]:
    lower_q = question.lower()
    asks_daily = any(token in lower_q for token in ["daily", "day by day", "per day", "by day"])
    refers_month = any(token in lower_q for token in ["that month", "this month", "the month"])
    asks_trend = any(token in lower_q for token in ["trend", "trending", "over time", "time series", "by date"])
    if not asks_daily or not refers_month or not asks_trend:
        return None

    resolved_months = _extract_referenced_months(conversation_context)
    if not resolved_months:
        return None

    clauses: list[str] = []
    for year, month in resolved_months:
        start_date = f"{year:04d}-{month:02d}-01"
        end_date = f"{year:04d}-{month:02d}-{last_day_of_month(year, month):02d}"
        clauses.append(f"(RIDERSHIP_DATE BETWEEN DATE '{start_date}' AND DATE '{end_date}')")

    where_sql = " OR ".join(clauses)
    requested_mode = extract_requested_mode(question)
    if requested_mode:
        where_sql = f"({where_sql}) AND MODE_NAME = '{requested_mode}'"

    return (
        "SELECT RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP "
        "FROM RIDERSHIP "
        f"WHERE {where_sql} "
        "GROUP BY RIDERSHIP_DATE "
        "ORDER BY RIDERSHIP_DATE"
    )


def _trend_grain(question: str) -> Optional[str]:
    lower_q = question.lower()
    if any(token in lower_q for token in ["biweekly", "bi-weekly", "fortnight", "fortnightly"]):
        return "biweekly"
    if any(token in lower_q for token in ["bimonthly", "bi-monthly", "bimontly", "every two months"]):
        return "bimonthly"
    if any(token in lower_q for token in ["monthly", "by month", "per month", "month-on-month", "month over month", "mom"]):
        return "monthly"
    if any(token in lower_q for token in ["weekly", "by week", "per week", "week-on-week", "week over week", "wow"]):
        return "weekly"
    if any(token in lower_q for token in ["daily", "day by day", "per day", "by day"]):
        return "daily"
    return None


def requested_trend_grain(question: str) -> Optional[str]:
    return _trend_grain(question)


def _parse_rank_token(token: str) -> Optional[int]:
    value = str(token or "").strip().lower()
    if not value:
        return None
    if value.isdigit():
        return int(value)
    return _NUMBER_WORDS.get(value)


def extract_requested_rank_count(question: str) -> Optional[int]:
    lower_q = question.lower()
    patterns = [
        r"\b(?:top|highest|lowest|bottom|least|most|busiest|quietest)\s+(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\b",
        r"\b(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:top|highest|lowest|bottom|least|most|busiest|quietest)\b",
        r"\b(?:top|bottom)\s+(?:station|stations|mode|modes)\s+(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, lower_q)
        if not match:
            continue
        parsed = _parse_rank_token(match.group(1))
        if parsed is not None:
            return max(1, int(parsed))
    return None


def extract_requested_rank_limit(
    question: str,
    default: int = 1,
    max_limit: int = MAX_SUPPORTED_RANK_LIMIT,
) -> int:
    parsed = extract_requested_rank_count(question)
    if parsed is None:
        return max(1, min(int(default), max_limit))
    return max(1, min(int(parsed), max_limit))


def _question_tokens(question: str) -> list[str]:
    return [token for token in re.findall(r"[a-z0-9]+", question.lower()) if token]


def _normalize_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


@lru_cache(maxsize=1)
def _mode_alias_candidates() -> tuple[tuple[str, str], ...]:
    candidates: list[tuple[str, str]] = []
    for mode_name in _KNOWN_MODE_NAMES:
        aliases = {
            mode_name,
            mode_name.replace("_", " "),
            mode_name.replace("RAIL_", "").replace("BUS_", "").replace("_", " "),
            mode_name.replace("RAIL_", "").replace("BUS_", ""),
        }
        aliases.update(_MODE_EXTRA_ALIASES.get(mode_name, []))
        for alias in aliases:
            normalized_alias = _normalize_text(alias)
            if normalized_alias:
                candidates.append((normalized_alias, mode_name))
    return tuple(sorted(candidates, key=lambda item: len(item[0]), reverse=True))


def extract_requested_mode(question: str) -> Optional[str]:
    raw_tokens = _question_tokens(question)
    normalized_question = _normalize_text(question)
    if not normalized_question:
        return None

    for normalized_alias, mode_name in _mode_alias_candidates():
        # Very short aliases like "ets" should match whole tokens only, not substrings
        # inside unrelated words such as "carpet".
        if len(normalized_alias) <= 3:
            if normalized_alias in raw_tokens:
                return mode_name
            continue
        if normalized_alias in normalized_question:
            return mode_name
    return None


def question_targets_station_data(question: str) -> bool:
    lower_q = question.lower()
    if any(token in lower_q for token in _STATION_QUERY_TOKENS):
        return True
    if extract_requested_mode(question) is not None:
        return False
    return extract_requested_station(question) is not None


def question_targets_od_pair_data(question: str) -> bool:
    lower_q = question.lower()
    if any(token in lower_q for token in _OD_PAIR_TOKENS):
        return True
    return (
        question_targets_station_data(question)
        and " from " in lower_q
        and " to " in lower_q
    )


def _station_aliases(station_name: str) -> set[str]:
    raw = str(station_name or "").strip()
    if not raw:
        return set()

    aliases = {raw}
    if ":" in raw:
        code, label = raw.split(":", 1)
        aliases.add(code.strip())
        aliases.add(label.strip())
        aliases.add(f"station {label.strip()}")
    return {alias for alias in aliases if alias}


def _station_alias_candidates(ttl_seconds: int = 3600) -> tuple[tuple[str, str], ...]:
    source = tuple(get_rapidrail_station_names_cached(ttl_seconds=ttl_seconds))
    now = time.time()

    with _STATION_ALIAS_CACHE_LOCK:
        if (
            _STATION_ALIAS_CACHE["payload"]
            and now < float(_STATION_ALIAS_CACHE["expires_at"])
            and _STATION_ALIAS_CACHE["source"] == source
        ):
            return _STATION_ALIAS_CACHE["payload"]

    candidates: list[tuple[str, str]] = []
    for station_name in source:
        for alias in _station_aliases(station_name):
            normalized_alias = _normalize_text(alias)
            if normalized_alias:
                candidates.append((normalized_alias, station_name))
    payload = tuple(sorted(candidates, key=lambda item: len(item[0]), reverse=True))

    with _STATION_ALIAS_CACHE_LOCK:
        _STATION_ALIAS_CACHE["source"] = source
        _STATION_ALIAS_CACHE["payload"] = payload
        _STATION_ALIAS_CACHE["expires_at"] = time.time() + max(1, int(ttl_seconds))
    return payload


def extract_requested_station(question: str) -> Optional[str]:
    stations = extract_requested_stations(question)
    return stations[0] if stations else None


def _extract_explicit_station_matches(question: str) -> list[str]:
    lower_q = question.lower()
    normalized_question = _normalize_text(question)
    if not normalized_question:
        return []

    matches: list[tuple[int, str]] = []
    for station_name in get_rapidrail_station_names_cached():
        raw_name = str(station_name).strip()
        if not raw_name:
            continue

        positions: list[int] = []
        normalized_station_name = _normalize_text(raw_name)
        if normalized_station_name:
            full_name_pos = normalized_question.find(normalized_station_name)
            if full_name_pos >= 0:
                positions.append(full_name_pos)

        if ":" in raw_name:
            code = raw_name.split(":", 1)[0].strip()
            if code:
                code_match = re.search(rf"\b{re.escape(code.lower())}\b", lower_q)
                if code_match:
                    positions.append(code_match.start())

        if positions:
            matches.append((min(positions), raw_name))

    ordered: list[str] = []
    seen: set[str] = set()
    for _, station_name in sorted(matches, key=lambda item: item[0]):
        if station_name not in seen:
            seen.add(station_name)
            ordered.append(station_name)
    return ordered


def extract_requested_stations(question: str) -> list[str]:
    lower_q = question.lower()
    if extract_requested_mode(question) is not None and not any(token in lower_q for token in _STATION_QUERY_TOKENS):
        return []

    normalized_question = _normalize_text(question)
    if not normalized_question:
        return []

    explicit_matches = _extract_explicit_station_matches(question)
    if explicit_matches:
        return explicit_matches

    matched: list[str] = []
    seen: set[str] = set()
    for normalized_alias, station_name in _station_alias_candidates():
        if normalized_alias in normalized_question:
            if station_name not in seen:
                seen.add(station_name)
                matched.append(station_name)
    return matched


def station_question_needs_name_clarification(question: str, requested_station: Optional[str]) -> bool:
    lower_q = question.lower()
    asks_trend = any(token in lower_q for token in ["trend", "trending", "over time", "time series", "by date"])
    if not asks_trend:
        return False
    return requested_station is None


def _has_token_like(question: str, targets: list[str], threshold: float = 0.78) -> bool:
    tokens = _question_tokens(question)
    for token in tokens:
        for target in targets:
            if token == target:
                return True
            if len(token) >= 4 and len(target) >= 4 and SequenceMatcher(None, token, target).ratio() >= threshold:
                return True
    return False


def asks_month_top_query(question: str) -> bool:
    lower_q = question.lower()
    if "which mode" in lower_q or "mode had" in lower_q or "mode has" in lower_q:
        return False
    if any(token in lower_q for token in ["trend", "trending", "over time", "time series", "by date"]):
        return any(
            phrase in lower_q
            for phrase in ["busiest month", "highest month", "top month", "peak month", "most busy month"]
        )
    return any(
        phrase in lower_q
        for phrase in [
            "busiest month",
            "highest month",
            "top month",
            "peak month",
            "most passenger trips month",
            "which month had the highest",
            "what month had the highest",
            "which month has the highest",
            "what month has the highest",
            "which month was the busiest",
            "what month was the busiest",
        ]
    )


def asks_month_low_query(question: str) -> bool:
    lower_q = question.lower()
    if "which mode" in lower_q or "mode had" in lower_q or "mode has" in lower_q:
        return False
    if any(token in lower_q for token in ["trend", "trending", "over time", "time series", "by date"]):
        return any(
            phrase in lower_q
            for phrase in ["lowest month", "least month", "weakest month", "quietest month", "smallest month"]
        )
    return any(
        phrase in lower_q
        for phrase in [
            "lowest month",
            "least month",
            "weakest month",
            "quietest month",
            "smallest month",
            "which month had the lowest",
            "what month had the lowest",
            "which month has the lowest",
            "what month has the lowest",
            "which month was the lowest",
            "what month was the lowest",
        ]
    )


def asks_day_top_query(question: str) -> bool:
    lower_q = question.lower()
    if any(token in lower_q for token in ["trend", "trending", "over time", "time series", "by date"]):
        return False
    return any(
        phrase in lower_q
        for phrase in [
            "busiest day",
            "highest day",
            "top day",
            "which day had the highest",
            "what day had the highest",
            "which day was the busiest",
            "what day was the busiest",
        ]
    )


def asks_day_low_query(question: str) -> bool:
    lower_q = question.lower()
    if any(token in lower_q for token in ["trend", "trending", "over time", "time series", "by date"]):
        return False
    return any(
        phrase in lower_q
        for phrase in [
            "lowest day",
            "least day",
            "weakest day",
            "quietest day",
            "which day had the lowest",
            "what day had the lowest",
            "which day was the lowest",
            "what day was the lowest",
        ]
    )


def _has_specific_rule_intent(question: str) -> bool:
    lower_q = question.lower()
    if asks_month_top_query(question) or asks_month_low_query(question) or asks_day_top_query(question) or asks_day_low_query(question):
        return True
    if any(
        token in lower_q
        for token in [
            "top mode",
            "busiest",
            "highest mode",
            "which mode had the highest",
            "which mode has the highest",
            "highest passenger trips",
            "highest trips",
            "most used mode",
            "most usage",
            "highest ridership",
        ]
    ):
        return True
    if any(
        token in lower_q
        for token in [
            "least used",
            "less usage",
            "lowest mode",
            "which mode had the lowest",
            "which mode has the lowest",
            "lowest passenger trips",
            "lowest trips",
            "minimum ridership",
            "smallest ridership",
        ]
    ):
        return True
    if any(
        token in lower_q
        for token in [
            "distinct dates",
            "how many dates",
            "number of dates",
            "count dates",
            "days in this dataset",
            "dates in this dataset",
        ]
    ):
        return True
    if any(token in lower_q for token in ["trend", "trending", "over time", "time series", "by date"]):
        return True
    if any(token in lower_q for token in ["average", "avg"]):
        return True
    return False


def _trend_sql_for_grain(grain: str) -> str:
    if grain == "monthly":
        bucket = "TRUNC(RIDERSHIP_DATE, 'MM')"
    elif grain == "weekly":
        bucket = "TRUNC(RIDERSHIP_DATE, 'IW')"
    elif grain == "biweekly":
        bucket = "TRUNC(RIDERSHIP_DATE, 'IW') - MOD(TRUNC(RIDERSHIP_DATE, 'IW') - DATE '2018-12-31', 14)"
    elif grain == "bimonthly":
        bucket = "ADD_MONTHS(TRUNC(RIDERSHIP_DATE, 'YYYY'), 2 * FLOOR((EXTRACT(MONTH FROM RIDERSHIP_DATE) - 1) / 2))"
    else:
        bucket = "RIDERSHIP_DATE"

    return (
        f"SELECT {bucket} AS RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP "
        "FROM RIDERSHIP "
        f"GROUP BY {bucket} "
        f"ORDER BY {bucket}"
    )


def _latest_year_scope_filter(table_name: str = "RIDERSHIP") -> str:
    return (
        f"RIDERSHIP_DATE BETWEEN TRUNC((SELECT MAX(RIDERSHIP_DATE) FROM {table_name}), 'YEAR') "
        f"AND (SELECT MAX(RIDERSHIP_DATE) FROM {table_name})"
    )


def _dataset_max_date(table_name: str = "RIDERSHIP") -> Optional[date]:
    if table_name == "RIDERSHIP":
        date_range = get_ridership_date_range_cached()
    else:
        date_range = get_table_date_range_cached(table_name)
    max_date = date_range.get("max_date")
    if not max_date:
        return None
    return datetime.strptime(max_date, "%Y-%m-%d").date()


def _relative_year_scope(question: str, anchor: date) -> Optional[tuple[str, str, str]]:
    lower_q = question.lower()

    if "last year" in lower_q:
        year = anchor.year - 1
        return f"{year}-01-01", f"{year}-12-31", f"last year ({year})"

    match = re.search(r"\b(?:last|past)\s+(\d+)\s+years?\b", lower_q)
    if not match:
        return None

    count = int(match.group(1))
    if count <= 0:
        return None
    start_year = anchor.year - count
    end_year = anchor.year - 1
    return f"{start_year}-01-01", f"{end_year}-12-31", f"last {count} years ({start_year} to {end_year})"


def _relative_multi_period_scope(question: str, anchor: date) -> Optional[tuple[str, str, str]]:
    lower_q = question.lower()

    day_match = re.search(r"\b(?:last|past)\s+(\d+)\s+days?\b", lower_q)
    if day_match:
        count = int(day_match.group(1))
        if count > 0:
            start = anchor - timedelta(days=count - 1)
            return iso_date(start), iso_date(anchor), f"last {count} days ({display_date(start)} to {display_date(anchor)})"

    week_match = re.search(r"\b(?:last|past)\s+(\d+)\s+weeks?\b", lower_q)
    if week_match:
        count = int(week_match.group(1))
        if count > 0:
            start = anchor - timedelta(days=(count * 7) - 1)
            return iso_date(start), iso_date(anchor), f"last {count} weeks ({display_date(start)} to {display_date(anchor)})"

    month_match = re.search(r"\b(?:last|past)\s+(\d+)\s+months?\b", lower_q)
    if month_match:
        count = int(month_match.group(1))
        if count > 0:
            current_month_start = date(anchor.year, anchor.month, 1)
            end = current_month_start - timedelta(days=1)
            start_month_start = add_months(current_month_start, -count)
            start = date(start_month_start.year, start_month_start.month, 1)
            return iso_date(start), iso_date(end), f"last {count} months ({start.strftime('%b %Y')} to {end.strftime('%b %Y')})"

    return None


def _relative_date_scope(
    question: str,
    table_name: str = "RIDERSHIP",
) -> Optional[tuple[str, str, str]]:
    lower_q = question.lower()
    anchor = _dataset_max_date(table_name=table_name)
    if anchor is None:
        return None

    if "today" in lower_q:
        iso = iso_date(anchor)
        return iso, iso, display_date(anchor)

    if "yesterday" in lower_q:
        target = anchor - timedelta(days=1)
        iso = iso_date(target)
        return iso, iso, display_date(target)

    if "this week" in lower_q:
        start = anchor - timedelta(days=anchor.weekday())
        return iso_date(start), iso_date(anchor), f"this week (through {display_date(anchor)})"

    if "last week" in lower_q and "last 2 week" not in lower_q and "last two week" not in lower_q:
        end = anchor - timedelta(days=anchor.weekday() + 1)
        start = end - timedelta(days=6)
        return iso_date(start), iso_date(end), f"last week ({display_date(start)} to {display_date(end)})"

    if any(token in lower_q for token in ["last 2 weeks", "last 2 week", "last two weeks", "last two week", "past 2 weeks", "past two weeks"]):
        end = anchor
        start = anchor - timedelta(days=13)
        return iso_date(start), iso_date(end), f"last 2 weeks ({iso_date(start)} to {iso_date(end)})"

    if any(token in lower_q for token in ["last 7 days", "past 7 days"]):
        end = anchor
        start = anchor - timedelta(days=6)
        return iso_date(start), iso_date(end), f"last 7 days ({display_date(start)} to {display_date(end)})"

    if "this month" in lower_q:
        start = date(anchor.year, anchor.month, 1)
        return iso_date(start), iso_date(anchor), f"this month (through {display_date(anchor)})"

    if "last month" in lower_q:
        year = anchor.year
        month = anchor.month - 1
        if month == 0:
            month = 12
            year -= 1
        start, end = month_bounds(year, month)
        return iso_date(start), iso_date(end), f"last month ({start.strftime('%b %Y')})"

    if "this quarter" in lower_q:
        quarter_start_month = ((anchor.month - 1) // 3) * 3 + 1
        start = date(anchor.year, quarter_start_month, 1)
        return iso_date(start), iso_date(anchor), f"this quarter (through {display_date(anchor)})"

    if any(token in lower_q for token in ["this year", "current year", "year to date", "ytd"]):
        start = date(anchor.year, 1, 1)
        return iso_date(start), iso_date(anchor), f"{anchor.year} year-to-date (through {display_date(anchor)})"

    relative_multi_scope = _relative_multi_period_scope(question, anchor)
    if relative_multi_scope:
        return relative_multi_scope

    relative_year_scope = _relative_year_scope(question, anchor)
    if relative_year_scope:
        return relative_year_scope

    return None


def _explicit_year_scope_filter(lower_q: str) -> Optional[str]:
    years = sorted({int(year) for year in re.findall(r"\b(20\d{2})\b", lower_q)})
    if not years:
        return None
    if len(years) == 1:
        year = years[0]
        return f"RIDERSHIP_DATE BETWEEN DATE '{year}-01-01' AND DATE '{year}-12-31'"
    return f"RIDERSHIP_DATE BETWEEN DATE '{years[0]}-01-01' AND DATE '{years[-1]}-12-31'"


def question_has_explicit_date_scope(question: str) -> bool:
    lower_q = question.lower()
    if _relative_date_scope(question) is not None:
        return True
    if _explicit_year_scope_filter(lower_q) is not None:
        return True
    if re.search(
        r"\b("
        r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
        r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
        r")\s+\d{4}\b",
        lower_q,
    ):
        return True
    return False


def _date_scope_filter(
    question: str,
    scope_override: Optional[dict[str, str]] = None,
    table_name: str = "RIDERSHIP",
) -> Optional[str]:
    lower_q = question.lower()
    relative_scope = _relative_date_scope(question, table_name=table_name)
    if relative_scope:
        start_date, end_date, _ = relative_scope
        return f"RIDERSHIP_DATE BETWEEN DATE '{start_date}' AND DATE '{end_date}'"
    if any(token in lower_q for token in ["this year", "current year", "year to date", "ytd"]):
        return _latest_year_scope_filter(table_name=table_name)
    explicit_year_filter = _explicit_year_scope_filter(lower_q)
    if explicit_year_filter:
        return explicit_year_filter
    if scope_override and scope_override.get("start_date") and scope_override.get("end_date"):
        return (
            f"RIDERSHIP_DATE BETWEEN DATE '{scope_override['start_date']}' "
            f"AND DATE '{scope_override['end_date']}'"
        )
    return None


def _where_clause(
    question: str,
    scope_override: Optional[dict[str, str]] = None,
    table_name: str = "RIDERSHIP",
) -> Optional[str]:
    clauses: list[str] = []
    date_scope_filter = _date_scope_filter(question, scope_override=scope_override, table_name=table_name)
    if date_scope_filter:
        clauses.append(date_scope_filter)
    requested_mode = extract_requested_mode(question)
    if requested_mode:
        clauses.append(f"MODE_NAME = '{requested_mode}'")
    if not clauses:
        return None
    return " AND ".join(clauses)


def _default_mode_compare_sql(
    question: str,
    scope_override: Optional[dict[str, str]] = None,
) -> str:
    sql = "SELECT MODE_NAME, SUM(RIDERSHIP) AS RIDERSHIP FROM RIDERSHIP "
    where_clause = _where_clause(question, scope_override=scope_override, table_name="RIDERSHIP")
    if where_clause:
        sql += f"WHERE {where_clause} "
    sql += "GROUP BY MODE_NAME ORDER BY RIDERSHIP DESC"
    return sql


def _station_activity_subquery(
    question: str,
    scope_override: Optional[dict[str, str]] = None,
) -> str:
    date_scope_filter = _date_scope_filter(
        question,
        scope_override=scope_override,
        table_name=_RAPIDRAIL_OD_TABLE,
    )

    origin_clauses = ["UPPER(ORIGIN_STATION) NOT LIKE '%ALL STATIONS%'"]
    destination_clauses = ["UPPER(DESTINATION_STATION) NOT LIKE '%ALL STATIONS%'"]
    if date_scope_filter:
        origin_clauses.append(date_scope_filter)
        destination_clauses.append(date_scope_filter)

    origin_where = " AND ".join(origin_clauses)
    destination_where = " AND ".join(destination_clauses)

    return (
        "SELECT RIDERSHIP_DATE, STATION_NAME, SUM(RIDERSHIP) AS RIDERSHIP FROM ("
        "SELECT RIDERSHIP_DATE, ORIGIN_STATION AS STATION_NAME, RIDERSHIP "
        f"FROM {_RAPIDRAIL_OD_TABLE} WHERE {origin_where} "
        "UNION ALL "
        "SELECT RIDERSHIP_DATE, DESTINATION_STATION AS STATION_NAME, RIDERSHIP "
        f"FROM {_RAPIDRAIL_OD_TABLE} WHERE {destination_where}"
        ") STATION_MOVEMENTS "
        "GROUP BY RIDERSHIP_DATE, STATION_NAME"
    )


def generate_station_sql(
    question: str,
    scope_override: Optional[dict[str, str]] = None,
    requested_station: Optional[str] = None,
    requested_stations: Optional[list[str]] = None,
) -> str:
    lower_q = question.lower()
    requested_stations = [
        str(station).strip()
        for station in (requested_stations or extract_requested_stations(question))
        if str(station).strip()
    ]
    requested_station = requested_station or (requested_stations[0] if len(requested_stations) == 1 else None)
    station_activity_sql = _station_activity_subquery(question, scope_override=scope_override)
    escaped_station = requested_station.replace("'", "''") if requested_station else None
    escaped_stations = [station.replace("'", "''") for station in requested_stations]

    asks_top = any(token in lower_q for token in ["busiest", "highest", "top", "most"])
    asks_low = any(token in lower_q for token in ["lowest", "least", "quietest", "smallest"])
    asks_trend = any(token in lower_q for token in ["trend", "trending", "over time", "time series", "by date"])

    if asks_trend and len(escaped_stations) > 1:
        station_list_sql = ", ".join(f"'{station}'" for station in escaped_stations)
        return (
            "SELECT RIDERSHIP_DATE, STATION_NAME, SUM(RIDERSHIP) AS RIDERSHIP "
            f"FROM ({station_activity_sql}) STATION_DAILY "
            f"WHERE STATION_NAME IN ({station_list_sql}) "
            "GROUP BY RIDERSHIP_DATE, STATION_NAME "
            "ORDER BY RIDERSHIP_DATE, STATION_NAME"
        )

    if asks_trend and requested_station:
        return (
            "SELECT RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP "
            f"FROM ({station_activity_sql}) STATION_DAILY "
            f"WHERE STATION_NAME = '{escaped_station}' "
            "GROUP BY RIDERSHIP_DATE "
            "ORDER BY RIDERSHIP_DATE"
        )

    if asks_low:
        limit = extract_requested_rank_limit(question, default=1)
        return (
            "SELECT STATION_NAME, SUM(RIDERSHIP) AS RIDERSHIP "
            f"FROM ({station_activity_sql}) STATION_DAILY "
            "GROUP BY STATION_NAME "
            f"ORDER BY RIDERSHIP ASC FETCH FIRST {limit} ROWS ONLY"
        )

    if asks_top or requested_station is None:
        limit = extract_requested_rank_limit(question, default=1) if asks_top else 10
        return (
            "SELECT STATION_NAME, SUM(RIDERSHIP) AS RIDERSHIP "
            f"FROM ({station_activity_sql}) STATION_DAILY "
            "GROUP BY STATION_NAME "
            f"ORDER BY RIDERSHIP DESC FETCH FIRST {limit} ROWS ONLY"
        )

    return (
        "SELECT STATION_NAME, SUM(RIDERSHIP) AS RIDERSHIP "
        f"FROM ({station_activity_sql}) STATION_DAILY "
        f"WHERE STATION_NAME = '{escaped_station}' "
        "GROUP BY STATION_NAME "
        "ORDER BY RIDERSHIP DESC"
    )


def _rule_based_sql(
    question: str,
    scope_override: Optional[dict[str, str]] = None,
) -> str:
    lower_q = question.lower()
    trend_grain = _trend_grain(question)
    where_clause = _where_clause(question, scope_override=scope_override)
    asks_period_top = asks_month_top_query(question)
    asks_period_low = asks_month_low_query(question)
    asks_day_top = asks_day_top_query(question)
    asks_day_low = asks_day_low_query(question)

    if asks_day_top or asks_day_low:
        sql = "SELECT RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP FROM RIDERSHIP "
        if where_clause:
            sql += f"WHERE {where_clause} "
        sql += "GROUP BY RIDERSHIP_DATE "
        sql += "ORDER BY RIDERSHIP DESC " if asks_day_top else "ORDER BY RIDERSHIP ASC "
        sql += "FETCH FIRST 1 ROWS ONLY"
        return sql

    if asks_period_top or asks_period_low:
        sql = "SELECT TRUNC(RIDERSHIP_DATE, 'MM') AS RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP FROM RIDERSHIP "
        if where_clause:
            sql += f"WHERE {where_clause} "
        sql += "GROUP BY TRUNC(RIDERSHIP_DATE, 'MM') "
        sql += "ORDER BY RIDERSHIP DESC " if asks_period_top else "ORDER BY RIDERSHIP ASC "
        sql += "FETCH FIRST 1 ROWS ONLY"
        return sql

    if any(
        token in lower_q
        for token in [
            "top mode",
            "busiest",
            "highest mode",
            "which mode had the highest",
            "which mode has the highest",
            "highest passenger trips",
            "highest trips",
            "most used mode",
            "most usage",
            "highest ridership",
        ]
    ):
        limit = extract_requested_rank_limit(question, default=1)
        sql = "SELECT MODE_NAME, SUM(RIDERSHIP) AS RIDERSHIP FROM RIDERSHIP "
        if where_clause:
            sql += f"WHERE {where_clause} "
        sql += f"GROUP BY MODE_NAME ORDER BY RIDERSHIP DESC FETCH FIRST {limit} ROWS ONLY"
        return sql

    if any(
        token in lower_q
        for token in [
            "least used",
            "less usage",
            "lowest mode",
            "which mode had the lowest",
            "which mode has the lowest",
            "lowest passenger trips",
            "lowest trips",
            "minimum ridership",
            "smallest ridership",
        ]
    ):
        limit = extract_requested_rank_limit(question, default=1)
        sql = "SELECT MODE_NAME, SUM(RIDERSHIP) AS RIDERSHIP FROM RIDERSHIP "
        if where_clause:
            sql += f"WHERE {where_clause} "
        sql += f"GROUP BY MODE_NAME ORDER BY RIDERSHIP ASC FETCH FIRST {limit} ROWS ONLY"
        return sql

    if any(
        token in lower_q
        for token in [
            "distinct dates",
            "how many dates",
            "number of dates",
            "count dates",
            "days in this dataset",
            "dates in this dataset",
        ]
    ):
        return "SELECT COUNT(DISTINCT RIDERSHIP_DATE) AS DATE_COUNT FROM RIDERSHIP"

    if any(token in lower_q for token in ["trend", "trending", "over time", "time series", "by date"]):
        sql = _trend_sql_for_grain(trend_grain or "daily")
        if where_clause:
            bucket_sql = sql.replace(" FROM RIDERSHIP ", f" FROM RIDERSHIP WHERE {where_clause} ", 1)
            return bucket_sql
        return sql

    if any(token in lower_q for token in ["average", "avg"]):
        sql = "SELECT MODE_NAME, AVG(RIDERSHIP) AS AVG_RIDERSHIP FROM RIDERSHIP "
        if where_clause:
            sql += f"WHERE {where_clause} "
        sql += "GROUP BY MODE_NAME ORDER BY AVG_RIDERSHIP DESC"
        return sql

    return _default_mode_compare_sql(question, scope_override=scope_override)


def _extract_select_sql(text: str) -> Optional[str]:
    if not text:
        return None
    match = re.search(r"(?is)\bselect\b.+", text)
    if not match:
        return None
    sql = match.group(0).strip()
    if ";" in sql:
        sql = sql.split(";", 1)[0].strip()
    if not sql.lower().startswith("select"):
        return None
    return sql


def _cache_key(question: str, conversation_context: Optional[str]) -> str:
    context = (conversation_context or "").strip().lower()
    return f"{_LLM.provider}|{_LLM.model}|{question.strip().lower()}|{context}"


def _cache_get(question: str, conversation_context: Optional[str]) -> Optional[str]:
    key = _cache_key(question, conversation_context)
    now = time.time()
    with _SQL_CACHE_LOCK:
        cached = _SQL_CACHE.get(key)
        if not cached:
            return None
        sql, expires_at = cached
        if now >= expires_at:
            _SQL_CACHE.pop(key, None)
            return None
        return sql


def _cache_set(question: str, conversation_context: Optional[str], sql: str) -> None:
    key = _cache_key(question, conversation_context)
    expires_at = time.time() + max(1, int(_LLM.sql_cache_ttl_seconds))
    with _SQL_CACHE_LOCK:
        _SQL_CACHE[key] = (sql, expires_at)


def _should_force_rule_sql(
    question: str,
    scope_override: Optional[dict[str, str]] = None,
) -> bool:
    # Keep deterministic SQL for structured analytics questions and scoped follow-ups
    # so session carry-forward and dashboard state stay aligned.
    if scope_override and scope_override.get("start_date") and scope_override.get("end_date"):
        return True
    if question_has_explicit_date_scope(question):
        return True
    return _has_specific_rule_intent(question)


def _should_force_rule_answer(question: str) -> bool:
    # Structured analytics questions already have deterministic summaries that match
    # the dashboard cards and follow-up expectations more reliably than free-form NLG.
    return _has_specific_rule_intent(question) or question_targets_station_data(question)


def _default_intent_payload() -> dict[str, Any]:
    return {
        "intent_family": "unknown",
        "subject": "unknown",
        "shape": "unknown",
        "needs_visual": False,
        "confidence": 0.0,
    }


def _extract_json_object(raw_text: str) -> Optional[dict[str, Any]]:
    text = str(raw_text or "").strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        pass

    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None


def _sanitize_intent_payload(payload: Optional[dict[str, Any]]) -> dict[str, Any]:
    sanitized = _default_intent_payload()
    if not isinstance(payload, dict):
        return sanitized

    intent_family = str(payload.get("intent_family", "")).strip().lower()
    subject = str(payload.get("subject", "")).strip().lower()
    shape = str(payload.get("shape", "")).strip().lower()
    needs_visual_raw = payload.get("needs_visual", False)
    confidence_raw = payload.get("confidence", 0.0)

    if intent_family in _INTENT_FAMILIES:
        sanitized["intent_family"] = intent_family
    if subject in _INTENT_SUBJECTS:
        sanitized["subject"] = subject
    if shape in _INTENT_SHAPES:
        sanitized["shape"] = shape

    if isinstance(needs_visual_raw, str):
        sanitized["needs_visual"] = needs_visual_raw.strip().lower() in {"1", "true", "yes", "on"}
    else:
        sanitized["needs_visual"] = bool(needs_visual_raw)

    try:
        confidence = float(confidence_raw)
    except Exception:
        confidence = 0.0
    sanitized["confidence"] = max(0.0, min(1.0, confidence))
    return sanitized


def classify_chat_intent(
    question: str,
    conversation_context: Optional[str] = None,
) -> dict[str, Any]:
    provider = (_LLM.provider or "").strip().lower()
    if provider != "oci_genai" or not _LLM.hybrid_intent_enabled:
        return _default_intent_payload()

    try:
        import oci
        from oci.generative_ai_inference import GenerativeAiInferenceClient
        from oci.generative_ai_inference.models import (
            ChatDetails,
            CohereChatRequest,
            OnDemandServingMode,
        )
    except Exception as exc:
        logger.warning("OCI SDK unavailable for hybrid intent detection: %s", exc)
        return _default_intent_payload()

    if not _LLM.oci_compartment_id:
        logger.warning("OCI_GENAI_COMPARTMENT_ID missing for hybrid intent detection")
        return _default_intent_payload()

    try:
        auth_type = _LLM.oci_auth_type.strip().lower()
        endpoint = _LLM.oci_endpoint or (
            f"https://inference.generativeai.{_LLM.oci_region}.oci.oraclecloud.com"
        )
        if auth_type == "instance_principal":
            signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
            config: dict[str, Any] = {}
            client = GenerativeAiInferenceClient(
                config=config,
                signer=signer,
                service_endpoint=endpoint,
            )
        else:
            expanded_config = _LLM.oci_config_file
            if expanded_config.startswith("~"):
                import os

                expanded_config = os.path.expanduser(expanded_config)
            config = oci.config.from_file(expanded_config, _LLM.oci_config_profile)
            client = GenerativeAiInferenceClient(
                config=config,
                service_endpoint=endpoint,
            )

        context_block = ""
        if conversation_context:
            context_block = (
                "\n\nRecent conversation context (use only to resolve references like 'that', 'same data', or follow-ups):\n"
                f"{conversation_context}\n"
            )
        prompt = (
            f"{_INTENT_SYSTEM_PROMPT}{context_block}\n\n"
            f"Question: {question}\n"
            "JSON:"
        )

        chat_request = CohereChatRequest(
            message=prompt,
            temperature=0.0,
            max_tokens=min(int(_LLM.answer_max_tokens), 220),
        )
        details = ChatDetails(
            compartment_id=_LLM.oci_compartment_id,
            serving_mode=OnDemandServingMode(model_id=_LLM.model),
            chat_request=chat_request,
        )
        response = client.chat(details)
        payload = oci.util.to_dict(response.data)
        text_candidates: list[str] = []

        for key in ("text", "generated_text", "output_text"):
            val = payload.get(key)
            if isinstance(val, str):
                text_candidates.append(val)

        chat_resp = payload.get("chat_response")
        if isinstance(chat_resp, dict):
            for key in ("text", "generated_text"):
                val = chat_resp.get(key)
                if isinstance(val, str):
                    text_candidates.append(val)
            choices = chat_resp.get("choices")
            if isinstance(choices, list):
                for choice in choices:
                    if not isinstance(choice, dict):
                        continue
                    message = choice.get("message")
                    if not isinstance(message, dict):
                        continue
                    content = message.get("content")
                    if isinstance(content, str):
                        text_candidates.append(content)
                    elif isinstance(content, list):
                        for part in content:
                            if isinstance(part, dict) and isinstance(part.get("text"), str):
                                text_candidates.append(part["text"])

        for candidate in text_candidates:
            parsed = _extract_json_object(candidate)
            if parsed:
                return _sanitize_intent_payload(parsed)

        logger.warning("Hybrid intent detection returned no valid JSON")
        return _default_intent_payload()
    except Exception as exc:
        logger.warning("Hybrid intent detection failed: %s", exc)
        return _default_intent_payload()


def _try_oci_genai_sql(question: str, conversation_context: Optional[str] = None) -> Optional[str]:
    try:
        import oci
        from oci.generative_ai_inference import GenerativeAiInferenceClient
        from oci.generative_ai_inference.models import (
            ChatDetails,
            CohereChatRequest,
            OnDemandServingMode,
        )
    except Exception as exc:
        logger.warning("OCI SDK unavailable, fallback to rules: %s", exc)
        return None

    if not _LLM.oci_compartment_id:
        logger.warning("OCI_GENAI_COMPARTMENT_ID missing, fallback to rules")
        return None

    try:
        auth_type = _LLM.oci_auth_type.strip().lower()
        endpoint = _LLM.oci_endpoint or (
            f"https://inference.generativeai.{_LLM.oci_region}.oci.oraclecloud.com"
        )
        if auth_type == "instance_principal":
            signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
            config: dict[str, Any] = {}
            client = GenerativeAiInferenceClient(
                config=config,
                signer=signer,
                service_endpoint=endpoint,
            )
        else:
            expanded_config = _LLM.oci_config_file
            if expanded_config.startswith("~"):
                import os

                expanded_config = os.path.expanduser(expanded_config)
            config = oci.config.from_file(expanded_config, _LLM.oci_config_profile)
            client = GenerativeAiInferenceClient(
                config=config,
                service_endpoint=endpoint,
            )

        context_block = ""
        if conversation_context:
            context_block = (
                "\n\nConversation context (latest turns, use this to resolve follow-up references):\n"
                f"{conversation_context}\n"
            )
        prompt = f"{_SQL_GEN_SYSTEM_PROMPT}{context_block}\nQuestion: {question}\nSQL:"

        chat_request = CohereChatRequest(
            message=prompt,
            temperature=float(_LLM.temperature),
            max_tokens=int(_LLM.max_tokens),
        )
        details = ChatDetails(
            compartment_id=_LLM.oci_compartment_id,
            serving_mode=OnDemandServingMode(model_id=_LLM.model),
            chat_request=chat_request,
        )
        response = client.chat(details)

        payload = oci.util.to_dict(response.data)
        text_candidates: list[str] = []

        for key in ("text", "generated_text", "output_text"):
            val = payload.get(key)
            if isinstance(val, str):
                text_candidates.append(val)

        chat_resp = payload.get("chat_response")
        if isinstance(chat_resp, dict):
            for key in ("text", "generated_text"):
                val = chat_resp.get(key)
                if isinstance(val, str):
                    text_candidates.append(val)
            choices = chat_resp.get("choices")
            if isinstance(choices, list):
                for choice in choices:
                    if not isinstance(choice, dict):
                        continue
                    message = choice.get("message")
                    if isinstance(message, dict):
                        content = message.get("content")
                        if isinstance(content, str):
                            text_candidates.append(content)
                        if isinstance(content, list):
                            for part in content:
                                if isinstance(part, dict) and isinstance(part.get("text"), str):
                                    text_candidates.append(part["text"])

        for candidate in text_candidates:
            sql = _extract_select_sql(candidate)
            if sql:
                return sql

        logger.warning("OCI GenAI response did not contain valid SQL, fallback to rules")
        return None
    except Exception as exc:
        logger.warning("OCI GenAI call failed, fallback to rules: %s", exc)
        return None


def _try_oci_genai_answer(
    question: str,
    sql_rows: list[dict[str, Any]],
    kpis: dict[str, Any],
    dashboard_context: Optional[dict[str, Any]] = None,
    conversation_context: Optional[str] = None,
    reasoning_context: Optional[dict[str, Any]] = None,
) -> Optional[str]:
    try:
        import oci
        from oci.generative_ai_inference import GenerativeAiInferenceClient
        from oci.generative_ai_inference.models import (
            ChatDetails,
            CohereChatRequest,
            OnDemandServingMode,
        )
    except Exception as exc:
        logger.warning("OCI SDK unavailable for answer generation, fallback to rules: %s", exc)
        return None

    if not _LLM.oci_compartment_id:
        logger.warning("OCI_GENAI_COMPARTMENT_ID missing for answer generation, fallback to rules")
        return None

    try:
        auth_type = _LLM.oci_auth_type.strip().lower()
        endpoint = _LLM.oci_endpoint or (
            f"https://inference.generativeai.{_LLM.oci_region}.oci.oraclecloud.com"
        )
        if auth_type == "instance_principal":
            signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
            config: dict[str, Any] = {}
            client = GenerativeAiInferenceClient(
                config=config,
                signer=signer,
                service_endpoint=endpoint,
            )
        else:
            expanded_config = _LLM.oci_config_file
            if expanded_config.startswith("~"):
                import os

                expanded_config = os.path.expanduser(expanded_config)
            config = oci.config.from_file(expanded_config, _LLM.oci_config_profile)
            client = GenerativeAiInferenceClient(
                config=config,
                service_endpoint=endpoint,
            )

        rows_preview = sql_rows[:20]
        dashboard_payload = dashboard_context or {}
        trend_preview = (dashboard_payload.get("trend_data") or [])[:10]
        mode_preview = (dashboard_payload.get("mode_data") or [])[:10]
        summary = dashboard_payload.get("summary")
        context_block = (conversation_context or "").strip()
        reason_block = reasoning_context or {}

        prompt = (
            f"{_ANSWER_SYSTEM_PROMPT}\n\n"
            f"User question: {question}\n"
            f"KPI context: {json.dumps(kpis, ensure_ascii=True)}\n"
            f"SQL rows: {json.dumps(rows_preview, ensure_ascii=True)}\n\n"
            f"Dashboard summary: {json.dumps(summary, ensure_ascii=True)}\n"
            f"Dashboard trend preview: {json.dumps(trend_preview, ensure_ascii=True)}\n"
            f"Dashboard mode preview: {json.dumps(mode_preview, ensure_ascii=True)}\n\n"
            f"Recent conversation context: {json.dumps(context_block, ensure_ascii=True)}\n\n"
            f"Reasoning context (Malaysia): {json.dumps(reason_block, ensure_ascii=True)}\n\n"
            "Final answer:"
        )

        chat_request = CohereChatRequest(
            message=prompt,
            temperature=float(_LLM.temperature),
            max_tokens=int(_LLM.answer_max_tokens),
        )
        details = ChatDetails(
            compartment_id=_LLM.oci_compartment_id,
            serving_mode=OnDemandServingMode(model_id=_LLM.model),
            chat_request=chat_request,
        )
        response = client.chat(details)
        payload = oci.util.to_dict(response.data)

        for key in ("text", "generated_text", "output_text"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()

        chat_resp = payload.get("chat_response")
        if isinstance(chat_resp, dict):
            for key in ("text", "generated_text"):
                val = chat_resp.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
            choices = chat_resp.get("choices")
            if isinstance(choices, list):
                for choice in choices:
                    if not isinstance(choice, dict):
                        continue
                    message = choice.get("message")
                    if not isinstance(message, dict):
                        continue
                    content = message.get("content")
                    if isinstance(content, str) and content.strip():
                        return content.strip()
                    if isinstance(content, list):
                        for part in content:
                            if isinstance(part, dict):
                                text = part.get("text")
                                if isinstance(text, str) and text.strip():
                                    return text.strip()
        return None
    except Exception as exc:
        logger.warning("OCI GenAI answer generation failed, fallback to rules: %s", exc)
        return None


def _try_oci_genai_smalltalk_answer(
    question: str,
    conversation_context: Optional[str] = None,
) -> Optional[str]:
    try:
        import oci
        from oci.generative_ai_inference import GenerativeAiInferenceClient
        from oci.generative_ai_inference.models import (
            ChatDetails,
            CohereChatRequest,
            OnDemandServingMode,
        )
    except Exception as exc:
        logger.warning("OCI SDK unavailable for smalltalk generation, fallback to rules: %s", exc)
        return None

    if not _LLM.oci_compartment_id:
        logger.warning("OCI_GENAI_COMPARTMENT_ID missing for smalltalk generation, fallback to rules")
        return None

    try:
        auth_type = _LLM.oci_auth_type.strip().lower()
        endpoint = _LLM.oci_endpoint or (
            f"https://inference.generativeai.{_LLM.oci_region}.oci.oraclecloud.com"
        )
        if auth_type == "instance_principal":
            signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
            config: dict[str, Any] = {}
            client = GenerativeAiInferenceClient(
                config=config,
                signer=signer,
                service_endpoint=endpoint,
            )
        else:
            expanded_config = _LLM.oci_config_file
            if expanded_config.startswith("~"):
                import os

                expanded_config = os.path.expanduser(expanded_config)
            config = oci.config.from_file(expanded_config, _LLM.oci_config_profile)
            client = GenerativeAiInferenceClient(
                config=config,
                service_endpoint=endpoint,
            )

        context_block = ""
        if conversation_context:
            context_block = (
                "\n\nRecent conversation context:\n"
                f"{conversation_context}\n"
            )
        prompt = (
            f"{_SMALLTALK_SYSTEM_PROMPT}{context_block}\n\n"
            f"User message: {question}\n"
            "Reply:"
        )

        chat_request = CohereChatRequest(
            message=prompt,
            temperature=min(max(float(_LLM.temperature), 0.2), 0.7),
            max_tokens=min(int(_LLM.answer_max_tokens), 120),
        )
        details = ChatDetails(
            compartment_id=_LLM.oci_compartment_id,
            serving_mode=OnDemandServingMode(model_id=_LLM.model),
            chat_request=chat_request,
        )
        response = client.chat(details)
        payload = oci.util.to_dict(response.data)

        for key in ("text", "generated_text", "output_text"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()

        chat_resp = payload.get("chat_response")
        if isinstance(chat_resp, dict):
            for key in ("text", "generated_text"):
                val = chat_resp.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
            choices = chat_resp.get("choices")
            if isinstance(choices, list):
                for choice in choices:
                    if not isinstance(choice, dict):
                        continue
                    message = choice.get("message")
                    if not isinstance(message, dict):
                        continue
                    content = message.get("content")
                    if isinstance(content, str) and content.strip():
                        return content.strip()
                    if isinstance(content, list):
                        for part in content:
                            if isinstance(part, dict):
                                text = part.get("text")
                                if isinstance(text, str) and text.strip():
                                    return text.strip()
        return None
    except Exception as exc:
        logger.warning("OCI GenAI smalltalk generation failed, fallback to rules: %s", exc)
        return None


def _try_oci_genai_unknown_answer(
    question: str,
    conversation_context: Optional[str] = None,
) -> Optional[str]:
    try:
        import oci
        from oci.generative_ai_inference import GenerativeAiInferenceClient
        from oci.generative_ai_inference.models import (
            ChatDetails,
            CohereChatRequest,
            OnDemandServingMode,
        )
    except Exception as exc:
        logger.warning("OCI SDK unavailable for unknown generation, fallback to rules: %s", exc)
        return None

    if not _LLM.oci_compartment_id:
        logger.warning("OCI_GENAI_COMPARTMENT_ID missing for unknown generation, fallback to rules")
        return None

    try:
        auth_type = _LLM.oci_auth_type.strip().lower()
        endpoint = _LLM.oci_endpoint or (
            f"https://inference.generativeai.{_LLM.oci_region}.oci.oraclecloud.com"
        )
        if auth_type == "instance_principal":
            signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner()
            config: dict[str, Any] = {}
            client = GenerativeAiInferenceClient(
                config=config,
                signer=signer,
                service_endpoint=endpoint,
            )
        else:
            expanded_config = _LLM.oci_config_file
            if expanded_config.startswith("~"):
                import os

                expanded_config = os.path.expanduser(expanded_config)
            config = oci.config.from_file(expanded_config, _LLM.oci_config_profile)
            client = GenerativeAiInferenceClient(
                config=config,
                service_endpoint=endpoint,
            )

        context_block = ""
        if conversation_context:
            context_block = (
                "\n\nRecent conversation context:\n"
                f"{conversation_context}\n"
            )
        prompt = (
            f"{_UNKNOWN_SYSTEM_PROMPT}{context_block}\n\n"
            f"User message: {question}\n"
            "Reply:"
        )

        chat_request = CohereChatRequest(
            message=prompt,
            temperature=min(max(float(_LLM.temperature), 0.2), 0.6),
            max_tokens=min(int(_LLM.answer_max_tokens), 120),
        )
        details = ChatDetails(
            compartment_id=_LLM.oci_compartment_id,
            serving_mode=OnDemandServingMode(model_id=_LLM.model),
            chat_request=chat_request,
        )
        response = client.chat(details)
        payload = oci.util.to_dict(response.data)

        for key in ("text", "generated_text", "output_text"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()

        chat_resp = payload.get("chat_response")
        if isinstance(chat_resp, dict):
            for key in ("text", "generated_text"):
                val = chat_resp.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
            choices = chat_resp.get("choices")
            if isinstance(choices, list):
                for choice in choices:
                    if not isinstance(choice, dict):
                        continue
                    message = choice.get("message")
                    if not isinstance(message, dict):
                        continue
                    content = message.get("content")
                    if isinstance(content, str) and content.strip():
                        return content.strip()
                    if isinstance(content, list):
                        for part in content:
                            if isinstance(part, dict):
                                text = part.get("text")
                                if isinstance(text, str) and text.strip():
                                    return text.strip()
        return None
    except Exception as exc:
        logger.warning("OCI GenAI unknown generation failed, fallback to rules: %s", exc)
        return None


def generate_sql(
    question: str,
    conversation_context: Optional[str] = None,
    scope_override: Optional[dict[str, str]] = None,
) -> str:
    followup_sql = _followup_daily_month_sql(question, conversation_context=conversation_context)
    if followup_sql:
        return followup_sql

    forced_sql = _rule_based_sql(question, scope_override=scope_override)
    if _should_force_rule_sql(question, scope_override=scope_override):
        return forced_sql

    provider = (_LLM.provider or "rules").strip().lower()
    if provider == "oci_genai":
        cached = _cache_get(question, conversation_context)
        if cached:
            logger.info("Using cached SQL for question")
            return cached
        sql = _try_oci_genai_sql(question, conversation_context=conversation_context)
        if sql:
            _cache_set(question, conversation_context, sql)
            return sql
    return forced_sql


def generate_rule_sql(
    question: str,
    conversation_context: Optional[str] = None,
    scope_override: Optional[dict[str, str]] = None,
) -> str:
    return _followup_daily_month_sql(question, conversation_context=conversation_context) or _rule_based_sql(
        question,
        scope_override=scope_override,
    )


def is_default_fallback_sql(
    question: str,
    sql: str,
    scope_override: Optional[dict[str, str]] = None,
) -> bool:
    if _has_specific_rule_intent(question):
        return False
    normalized_sql = re.sub(r"\s+", " ", str(sql or "").strip()).lower()
    default_sql = re.sub(
        r"\s+",
        " ",
        _default_mode_compare_sql(question, scope_override=scope_override).strip(),
    ).lower()
    return bool(normalized_sql) and normalized_sql == default_sql


def _scope_prefix(scope_label: Optional[str]) -> str:
    text = str(scope_label or "").strip()
    if not text:
        return ""
    return f"Based on {text}, "


def _sentence(text: str) -> str:
    value = str(text or "").strip()
    if not value:
        return value
    return value[0].upper() + value[1:]


def _format_ranked_rows(
    rows: list[dict[str, Any]],
    *,
    label_key: str,
    value_key: str = "RIDERSHIP",
) -> str:
    parts: list[str] = []
    for idx, row in enumerate(rows, start=1):
        label = str(row.get(label_key, "N/A")).strip() or "N/A"
        value = int(float(row.get(value_key, 0) or 0))
        parts.append(f"{idx}. {label} ({value:,})")
    return "; ".join(parts)


def _format_focus_list(values: list[str]) -> str:
    cleaned = [str(value).strip() for value in values if str(value).strip()]
    if not cleaned:
        return "your selected items"
    if len(cleaned) == 1:
        return cleaned[0]
    if len(cleaned) == 2:
        return f"{cleaned[0]} and {cleaned[1]}"
    return f"{', '.join(cleaned[:-1])}, and {cleaned[-1]}"


def _time_bucket_label(value: Any, question: str) -> str:
    text = str(value or "").strip()
    if not text:
        return "the selected period"
    parsed = parse_date_text(text)
    if parsed is None:
        return text

    lower_q = question.lower()
    if "month" in lower_q or "monthly" in lower_q:
        return parsed.strftime("%b %Y")
    if "week" in lower_q:
        return f"week of {parsed.strftime('%d %b %Y')}"
    return parsed.strftime("%d %b %Y")


def _rule_based_answer(
    question: str,
    sql_rows: list[dict[str, Any]],
    kpis: dict[str, Any],
    dashboard_context: Optional[dict[str, Any]] = None,
) -> str:
    if not sql_rows:
        return "I could not find transport usage records for that question."

    lower_q = question.lower()
    scope_label = (dashboard_context or {}).get("scope_label")
    prefix = _scope_prefix(scope_label)
    if "what is ridership" in lower_q or "what is rides" in lower_q:
        return (
            "'Ridership' means the number of passenger trips recorded. "
            "'Rides' in this dashboard means the same thing: total passenger trips."
        )

    top_mode = kpis.get("top_mode", "N/A")
    total = int(float(kpis.get("total_ridership", 0) or 0))
    has_range = any(token in lower_q for token in ["between", "from", "until", "to"])
    asks_trend = any(
        token in lower_q
        for token in ["trend", "trending", "over time", "daily", "weekly", "biweekly", "bimonthly", "bimontly"]
    )
    asks_lowest = any(
        token in lower_q for token in ["least used", "less usage", "lowest mode", "minimum ridership", "lowest"]
    )
    asks_top = any(
        token in lower_q for token in ["busiest", "highest", "top", "most used", "most usage"]
    )

    first_row = sql_rows[0]

    if "DATE_COUNT" in first_row:
        value = int(float(first_row.get("DATE_COUNT", 0) or 0))
        return _sentence(f"{prefix}the dataset contains {value:,} distinct dates.")

    if "AVG_RIDERSHIP" in first_row and "MODE_NAME" in first_row:
        mode = first_row.get("MODE_NAME", "N/A")
        avg_val = float(first_row.get("AVG_RIDERSHIP", 0) or 0)
        return _sentence(f"{prefix}{mode} has the highest average passenger trips at {avg_val:,.0f} trips per day.")

    if "RIDERSHIP_DATE" in first_row:
        label = _time_bucket_label(first_row.get("RIDERSHIP_DATE"), question)
        value = int(float(first_row.get("RIDERSHIP", 0) or 0))
        if asks_day_top_query(question):
            return _sentence(f"{prefix}{label} is the busiest day in your query with {value:,} passenger trips.")
        if asks_day_low_query(question):
            return _sentence(f"{prefix}{label} is the lowest day in your query with {value:,} passenger trips.")
        requested_mode = extract_requested_mode(question)
        if asks_month_top_query(question):
            return _sentence(f"{prefix}{label} is the busiest month in your query with {value:,} passenger trips.")
        if asks_month_low_query(question):
            return _sentence(f"{prefix}{label} is the lowest month in your query with {value:,} passenger trips.")
        if asks_trend:
            requested_station_names: list[str] = []
            if "STATION_NAME" in first_row:
                seen_stations: set[str] = set()
                for row in sql_rows:
                    station_name = str(row.get("STATION_NAME", "")).strip()
                    if station_name and station_name not in seen_stations:
                        seen_stations.add(station_name)
                        requested_station_names.append(station_name)
            if len(requested_station_names) > 1:
                return _sentence(
                    f"{prefix}here is the trend for these {len(requested_station_names)} stations: "
                    f"{_format_focus_list(requested_station_names)}. Use the chart to compare the full time-series pattern."
                )
            requested_station = requested_station_names[0] if requested_station_names else extract_requested_station(question)
            if requested_station:
                return _sentence(
                    f"{prefix}here is the trend for {requested_station}. Use the chart to see the full time-series pattern."
                )
            if requested_mode:
                return _sentence(
                    f"{prefix}here is the trend for {requested_mode}. Use the chart to see the full time-series pattern."
                )
            return _sentence(f"{prefix}here is the trend for your selected period. Use the chart to see the full time-series pattern.")
        return _sentence(f"{prefix}date-based transport usage rows returned. Please refer to the trend chart.")

    if "STATION_NAME" in first_row and "RIDERSHIP" in first_row:
        requested_limit = extract_requested_rank_limit(question, default=1)
        ranked_rows = sql_rows[:requested_limit]
        station = first_row.get("STATION_NAME", "N/A")
        value = int(float(first_row.get("RIDERSHIP", 0) or 0))
        if asks_lowest and len(ranked_rows) > 1:
            ranked_text = _format_ranked_rows(ranked_rows, label_key="STATION_NAME")
            return _sentence(
                f"{prefix}the lowest {len(ranked_rows)} stations in your query scope are {ranked_text}."
            )
        if asks_lowest:
            return _sentence(f"{prefix}{station} has the lowest station usage in your query scope with {value:,} passenger trips.")
        if asks_top and len(ranked_rows) > 1:
            ranked_text = _format_ranked_rows(ranked_rows, label_key="STATION_NAME")
            return _sentence(
                f"{prefix}the top {len(ranked_rows)} stations in your query are {ranked_text}."
            )
        if asks_top:
            return _sentence(f"{prefix}{station} is the busiest station in your query with {value:,} passenger trips.")
        return _sentence(f"{prefix}{station} returned {value:,} passenger trips for this station-level query.")

    if "MODE_NAME" in first_row and "RIDERSHIP" in first_row:
        requested_limit = extract_requested_rank_limit(question, default=1)
        ranked_rows = sql_rows[:requested_limit]
        mode = first_row.get("MODE_NAME", top_mode)
        value = int(float(first_row.get("RIDERSHIP", 0) or 0))
        if asks_lowest and len(ranked_rows) > 1:
            ranked_text = _format_ranked_rows(ranked_rows, label_key="MODE_NAME")
            return _sentence(
                f"{prefix}the lowest {len(ranked_rows)} transport modes in your query scope are {ranked_text}."
            )
        if asks_lowest:
            return _sentence(f"{prefix}{mode} has the lowest transport usage in your query scope with {value:,} passenger trips.")
        if asks_top and len(ranked_rows) > 1:
            ranked_text = _format_ranked_rows(ranked_rows, label_key="MODE_NAME")
            return _sentence(
                f"{prefix}the top {len(ranked_rows)} transport modes in your query are {ranked_text}."
            )
        if asks_top:
            if has_range:
                return _sentence(f"{prefix}{mode} is the top mode for the requested period with {value:,} passenger trips.")
            return _sentence(f"{prefix}{mode} is the top mode in your query with {value:,} passenger trips.")
        return _sentence(f"{prefix}{mode} returned {value:,} passenger trips for this query.")

    return _sentence(f"{prefix}query analyzed successfully. Current overall top mode is {top_mode} ({total:,} total passenger trips in this dataset).")


def _is_causal_question(question: str) -> bool:
    q = question.lower()
    causal_tokens = ["why", "reason", "cause", "caused", "driver", "explain increase", "explain decrease"]
    change_tokens = ["increase", "decrease", "spike", "drop", "up", "down", "jump", "trend", "pattern", "like that"]
    return any(token in q for token in causal_tokens) and any(token in q for token in change_tokens)


def _is_suggestion_question(question: str) -> bool:
    q = question.lower()
    return any(
        token in q
        for token in [
            "suggest",
            "recommend",
            "recommendation",
            "what should",
            "what can we do",
            "improve",
            "action",
            "next step",
            "advice",
        ]
    )


def _limited_data_suggestion_answer(reasoning_context: Optional[dict[str, Any]] = None) -> str:
    context = reasoning_context or {}
    has_holidays = bool(context.get("holidays"))
    has_weather = bool(context.get("weather"))
    has_events = bool(context.get("service_events"))

    suggestions = [
        "Plan extra service capacity on historically high-demand dates and peak hours.",
        "Monitor low-demand days and optimize frequency carefully to avoid over-cutting service.",
        "Track monthly mode trends and set simple alert thresholds for unusual spikes or drops.",
    ]
    if has_holidays:
        suggestions.append("Prepare holiday-specific operations plans because holiday periods can shift demand patterns.")
    if has_weather:
        suggestions.append("Use weather-warning days as risk flags for demand and service reliability planning.")
    if has_events:
        suggestions.append("Map service events to demand changes to identify operational fixes with highest impact.")

    top = suggestions[:4]
    numbered = " ".join([f"{idx+1}) {item}" for idx, item in enumerate(top)])
    return (
        "With the current limited dataset, these are the safest suggestions I can give. "
        "They are directional, not final policy decisions. "
        + numbered
    )


def _causal_guarded_answer(
    question: str,
    sql_rows: list[dict[str, Any]],
    reasoning_context: Optional[dict[str, Any]] = None,
) -> str:
    context = reasoning_context or {}
    holidays = context.get("holidays") or []
    weather = context.get("weather") or []
    events = context.get("service_events") or []

    hint_parts: list[str] = []
    if holidays:
        names = [str(h.get("HOLIDAY_NAME", "")).strip() for h in holidays[:2] if h.get("HOLIDAY_NAME")]
        if names:
            hint_parts.append(f"near holidays such as {', '.join(names)}")
    if weather:
        hint_parts.append("with notable weather conditions in the same period")
    if events:
        hint_parts.append("with recorded transport service events in the same period")

    hint_text = ""
    if hint_parts:
        hint_text = (
            " Possible contributing factors in this Malaysia context are " + "; ".join(hint_parts) + ", "
            "but these are associations, not proven causation."
        )

    if not sql_rows:
        return (
            "I cannot determine the cause from this dataset because no rows were returned. "
            "This data only shows passenger trips by date and mode." + hint_text
        )

    first = sql_rows[0]
    if "RIDERSHIP_DATE" in first and "RIDERSHIP" in first and len(sql_rows) >= 2:
        try:
            start = float(sql_rows[0].get("RIDERSHIP", 0) or 0)
            end = float(sql_rows[-1].get("RIDERSHIP", 0) or 0)
            start_date = str(sql_rows[0].get("RIDERSHIP_DATE", ""))[:10]
            end_date = str(sql_rows[-1].get("RIDERSHIP_DATE", ""))[:10]
            delta = end - start
            direction = "increased" if delta >= 0 else "decreased"
            return (
                f"From {start_date} to {end_date}, passenger trips {direction} by {abs(int(delta)):,} "
                f"(from {int(start):,} to {int(end):,}). "
                "But the exact cause cannot be determined from this dataset alone because it only contains date, mode, and trip counts."
                + hint_text
            )
        except Exception:
            pass

    return (
        "I can describe what changed in the numbers, but I cannot determine the exact cause from this dataset alone. "
        "It only contains date, transport mode, and passenger trip counts." + hint_text
    )


def generate_answer(
    question: str,
    sql_rows: list[dict[str, Any]],
    kpis: dict[str, Any],
    dashboard_context: Optional[dict[str, Any]] = None,
    conversation_context: Optional[str] = None,
    reasoning_context: Optional[dict[str, Any]] = None,
) -> str:
    if _is_suggestion_question(question):
        return _limited_data_suggestion_answer(reasoning_context=reasoning_context)

    if _is_causal_question(question):
        return _causal_guarded_answer(question, sql_rows, reasoning_context=reasoning_context)

    if _should_force_rule_answer(question):
        return _rule_based_answer(question, sql_rows, kpis, dashboard_context=dashboard_context)

    provider = (_LLM.provider or "rules").strip().lower()
    if provider == "oci_genai":
        answer = _try_oci_genai_answer(
            question=question,
            sql_rows=sql_rows,
            kpis=kpis,
            dashboard_context=dashboard_context,
            conversation_context=conversation_context,
            reasoning_context=reasoning_context,
        )
        if answer:
            return answer
    return _rule_based_answer(question, sql_rows, kpis, dashboard_context=dashboard_context)


def generate_smalltalk_answer(
    question: str,
    conversation_context: Optional[str] = None,
) -> str:
    provider = (_LLM.provider or "rules").strip().lower()
    if provider == "oci_genai":
        answer = _try_oci_genai_smalltalk_answer(
            question=question,
            conversation_context=conversation_context,
        )
        if answer:
            return answer

    return (
        "No problem. Whenever you're ready, ask me about Malaysia transport trends, busiest modes, station analysis, or data coverage."
    )


def generate_unknown_answer(
    question: str,
    conversation_context: Optional[str] = None,
    fallback_text: Optional[str] = None,
) -> str:
    provider = (_LLM.provider or "rules").strip().lower()
    if provider == "oci_genai":
        answer = _try_oci_genai_unknown_answer(
            question=question,
            conversation_context=conversation_context,
        )
        if answer:
            return answer

    return (
        str(fallback_text or "").strip()
        or "I could not make sense of that. Please rephrase it, or ask me about Malaysia transport trends, busiest modes, station analysis, comparisons, or data coverage."
    )
