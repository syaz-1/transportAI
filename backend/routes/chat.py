import logging
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Callable, Optional

from fastapi import APIRouter, HTTPException

from backend.config import settings
from backend.models.request_models import ChatRequest, DatasetCoverageResponse
from backend.services.date_utils import (
    add_months,
    extract_date_bounds,
    format_date_label,
    format_month_label,
    month_bounds,
)
from backend.services.insight_service import build_insights
from backend.services.llm_service import (
    _FOCUS_LIST_SEPARATOR,
    MAX_SUPPORTED_RANK_LIMIT,
    asks_day_low_query,
    asks_day_top_query,
    asks_month_low_query,
    asks_month_top_query,
    extract_requested_rank_count,
    extract_requested_rank_limit,
    extract_requested_mode,
    extract_requested_station,
    extract_requested_stations,
    classify_chat_intent,
    generate_answer,
    generate_smalltalk_answer,
    generate_unknown_answer,
    generate_station_sql,
    is_default_fallback_sql,
    question_targets_od_pair_data,
    question_targets_station_data,
    question_has_explicit_date_scope,
    requested_trend_grain,
    station_question_needs_name_clarification,
    generate_rule_sql,
    generate_sql,
)
from backend.services.relationship_service import (
    analyze_relationship,
    detect_relationship_intent,
    relationship_needs_station,
)
from backend.services.sql_service import (
    get_dashboard_bundle_cached,
    get_rapidrail_od_date_range_cached,
    get_reasoning_context,
    get_ridership_date_range_cached,
    has_rapidrail_od_data_cached,
    run_select,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])

_SESSION_LOCK = threading.Lock()
_SESSION_MEMORY: dict[str, dict[str, Any]] = {}
_SESSION_TTL_SECONDS = 3600
_MAX_SESSION_TURNS = 8


def _is_smalltalk_question(question: str) -> bool:
    q = re.sub(r"[^a-z\s]", " ", question.lower()).strip()
    q = re.sub(r"\s+", " ", q)
    if not q:
        return True

    exact_phrases = {
        "hi",
        "hello",
        "hey",
        "hiya",
        "helo",
        "hai",
        "yo",
        "sup",
        "good morning",
        "good afternoon",
        "good evening",
        "good to see you",
        "nice to see you",
        "thanks",
        "thank you",
        "ok",
        "okay",
    }
    if q in exact_phrases:
        return True

    greeting_words = {"hi", "hello", "hey", "hiya", "helo", "hai"}
    friendly_address_words = {"team", "there", "all", "everyone", "guys", "friend", "friends"}
    tokens = [token for token in q.split(" ") if token]
    return bool(tokens) and len(tokens) <= 3 and (
        all(token in greeting_words for token in tokens)
        or (
            tokens[0] in greeting_words
            and all(token in friendly_address_words for token in tokens[1:])
        )
    )


def _is_unclear_question(question: str) -> bool:
    normalized = re.sub(r"[^a-z0-9\s]", " ", str(question or "").strip().lower())
    normalized = re.sub(r"\s+", " ", normalized).strip()
    if not normalized or _is_smalltalk_question(normalized):
        return False

    if any(char.isdigit() for char in normalized):
        return False

    if extract_requested_mode(normalized) or extract_requested_station(normalized):
        return False

    if question_targets_station_data(normalized) or question_targets_od_pair_data(normalized):
        return False

    tokens = [token for token in normalized.split(" ") if token]
    if len(tokens) != 1:
        return False

    token = tokens[0]
    if len(token) < 5:
        return False

    known_single_word_prompts = {
        "ridership",
        "coverage",
        "dataset",
        "datasets",
        "station",
        "stations",
        "trend",
        "trends",
        "daily",
        "weekly",
        "monthly",
        "yearly",
        "help",
        "busiest",
        "lowest",
        "highest",
        "compare",
        "comparison",
        "analytics",
        "insights",
        "continue",
        "repeat",
        "again",
        "thanks",
    }
    if token in known_single_word_prompts:
        return False

    if any(
        marker in normalized
        for marker in [
            "what",
            "which",
            "show",
            "trend",
            "compare",
            "mode",
            "station",
            "ridership",
            "data",
            "help",
            "cover",
            "define",
            "mean",
        ]
    ):
        return False

    return True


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


def _looks_like_analytics_request(question: str) -> bool:
    lower_q = str(question or "").strip().lower()
    if not lower_q:
        return False

    if question_has_explicit_date_scope(lower_q):
        return True
    if extract_requested_mode(lower_q) or extract_requested_station(lower_q):
        return True
    if question_targets_station_data(lower_q) or question_targets_od_pair_data(lower_q):
        return True

    return any(
        token in lower_q
        for token in [
            "show",
            "trend",
            "compare",
            "comparison",
            "busiest",
            "highest",
            "lowest",
            "top",
            "monthly",
            "weekly",
            "daily",
            "year",
            "month",
            "week",
            "mode",
            "station",
            "ridership",
            "usage",
            "history",
            "coverage",
            "data cover",
        ]
    )


def _looks_like_casual_chat(question: str) -> bool:
    lower_q = str(question or "").strip().lower()
    if not lower_q:
        return False

    if any(char.isdigit() for char in lower_q):
        return False

    conversational_markers = [
        "what's up",
        "whats up",
        "how are you",
        "hiya",
        "i am",
        "i'm",
        "im ",
        "good to see you",
        "nice to see you",
        "haha",
        "lol",
        "thanks",
        "thank you",
        "sorry",
        "okay",
        "ok",
        "lazy",
        "tired",
        "help me out",
    ]
    if any(marker in lower_q for marker in conversational_markers):
        return True

    tokens = [token for token in re.findall(r"[a-z']+", lower_q) if token]
    if not tokens:
        return False

    conversational_tokens = {
        "i", "am", "im", "i'm", "me", "my", "you", "your", "we", "us",
        "hey", "hello", "hi", "thanks", "thank", "sorry", "lazy", "tired",
        "okay", "ok", "haha", "lol", "bro", "hiya", "team", "everyone",
    }
    return len(tokens) >= 2 and sum(token in conversational_tokens for token in tokens) >= 2


def _generic_question_examples() -> list[str]:
    return [
        "Which mode had the highest passenger trips this year?",
        "Show the monthly trend for 2025.",
        "Which was the busiest month in the dataset?",
        "Compare the last 2 weeks of passenger trips.",
    ]


def _is_data_coverage_question(question: str) -> bool:
    lower_q = str(question or "").strip().lower()
    if not lower_q:
        return False
    asks_coverage = any(
        phrase in lower_q
        for phrase in [
            "what period does",
            "what period do",
            "what date range does",
            "what date range do",
            "what dates does",
            "what dates do",
            "how far back does",
            "how far back do",
            "coverage",
        ]
    ) or ("cover" in lower_q and any(token in lower_q for token in ["data", "dataset"]))
    if not asks_coverage:
        return False
    return any(
        token in lower_q
        for token in [
            "data",
            "dataset",
            "station data",
            "station dataset",
            "ridership data",
            "headline data",
            "main data",
            "od data",
            "rapid rail",
            "rapidrail",
        ]
    )


def _coverage_subject(question: str) -> str:
    lower_q = str(question or "").strip().lower()
    if any(
        token in lower_q
        for token in [
            "station data",
            "station dataset",
            "station-level",
            "od data",
            "rapid rail",
            "rapidrail",
        ]
    ):
        return "station"
    if any(
        token in lower_q
        for token in [
            "ridership data",
            "headline data",
            "main data",
            "mode data",
        ]
    ):
        return "headline"
    return "both"


def _data_coverage_response(question: str) -> dict[str, Any]:
    subject = _coverage_subject(question)
    return _data_coverage_response_for_subject(subject)


def _data_coverage_response_for_subject(subject: str) -> dict[str, Any]:
    subject = str(subject or "").strip().lower() or "both"

    ridership_range = get_ridership_date_range_cached()
    ridership_start = str(ridership_range.get("min_date") or "").strip()
    ridership_end = str(ridership_range.get("max_date") or "").strip()

    station_loaded = has_rapidrail_od_data_cached()
    station_range = get_rapidrail_od_date_range_cached() if station_loaded else {}
    station_start = str(station_range.get("min_date") or "").strip()
    station_end = str(station_range.get("max_date") or "").strip()

    if subject == "station":
        if station_loaded and station_start and station_end:
            answer = (
                f"The station-level Rapid Rail data currently covers "
                f"{format_date_label(station_start)} to {format_date_label(station_end)}."
            )
            summary = f"Station data coverage: {format_date_label(station_start)} to {format_date_label(station_end)}."
            return {
                "answer": answer,
                "summary": summary,
                "start_date": station_start,
                "end_date": station_end,
                "scope_label": summary.replace("Station data coverage: ", "").rstrip("."),
                "suggestions": [
                    "Which station is the busiest this year?",
                    "Show the daily trend for AG07: Masjid Jamek.",
                    "What period does the main ridership data cover?",
                ],
            }
        return {
            "answer": "The station-level Rapid Rail dataset is not loaded yet in this app.",
            "summary": "Station dataset is not loaded yet.",
            "suggestions": [
                "What period does the main ridership data cover?",
                "Which mode had the highest passenger trips this year?",
                "Show the monthly trend for this year.",
            ],
        }

    if subject == "headline":
        if ridership_start and ridership_end:
            answer = (
                f"The main ridership data currently covers "
                f"{format_date_label(ridership_start)} to {format_date_label(ridership_end)}."
            )
            summary = f"Main ridership coverage: {format_date_label(ridership_start)} to {format_date_label(ridership_end)}."
            return {
                "answer": answer,
                "summary": summary,
                "start_date": ridership_start,
                "end_date": ridership_end,
                "scope_label": summary.replace("Main ridership coverage: ", "").rstrip("."),
                "suggestions": [
                    "Which mode had the highest passenger trips this year?",
                    "Show the monthly trend for this year.",
                    "What period does the station data cover?",
                ],
            }

    station_text = (
        f"Station-level Rapid Rail data: {format_date_label(station_start)} to {format_date_label(station_end)}."
        if station_loaded and station_start and station_end
        else "Station-level Rapid Rail data: not loaded yet."
    )
    ridership_text = (
        f"Main ridership data: {format_date_label(ridership_start)} to {format_date_label(ridership_end)}."
        if ridership_start and ridership_end
        else "Main ridership data: not available."
    )
    return {
        "answer": f"{ridership_text} {station_text}",
        "summary": "Data coverage overview.",
        "suggestions": [
            "What period does the station data cover?",
            "What period does the main ridership data cover?",
            "Which mode had the highest passenger trips this year?",
        ],
    }


def _dataset_coverage_payload() -> dict[str, Any]:
    ridership_range = get_ridership_date_range_cached()
    ridership_start = str(ridership_range.get("min_date") or "").strip()
    ridership_end = str(ridership_range.get("max_date") or "").strip()

    station_loaded = has_rapidrail_od_data_cached()
    station_range = get_rapidrail_od_date_range_cached() if station_loaded else {}
    station_start = str(station_range.get("min_date") or "").strip()
    station_end = str(station_range.get("max_date") or "").strip()

    main_loaded = bool(ridership_start and ridership_end)
    main_text = (
        f"Main trip data currently covers {format_date_label(ridership_start)} to "
        f"{format_date_label(ridership_end)} and shows total passenger trips by transport mode or line for each date."
        if main_loaded
        else "Main trip data is not available yet."
    )
    station_text = (
        f"Station-level train data currently covers {format_date_label(station_start)} to "
        f"{format_date_label(station_end)} and is used for busiest station, station trend, and station comparison questions."
        if station_loaded and station_start and station_end
        else "Station-level train data is not loaded yet."
    )

    return {
        "main": {
            "loaded": main_loaded,
            "startDate": ridership_start,
            "endDate": ridership_end,
            "coverageText": main_text,
        },
        "station": {
            "loaded": bool(station_loaded and station_start and station_end),
            "startDate": station_start,
            "endDate": station_end,
            "coverageText": station_text,
        },
    }


@router.get("/dataset-coverage", response_model=DatasetCoverageResponse)
def dataset_coverage() -> DatasetCoverageResponse:
    return DatasetCoverageResponse(**_dataset_coverage_payload())


def _definition_response(subject: str) -> Optional[dict[str, Any]]:
    normalized = str(subject or "").strip().lower()
    if normalized == "ridership_term":
        return {
            "answer": (
                "In this app, ridership means passenger trips. "
                "It counts how many rides were taken, not how many unique people used the transport."
            ),
            "summary": "Ridership means passenger trips, not unique people.",
            "suggestions": [
                "Which mode had the highest passenger trips this year?",
                "What period does the main ridership data cover?",
                "Show the monthly trend for this year.",
            ],
        }
    if normalized == "od_term":
        return {
            "answer": (
                "OD means origin and destination. "
                "In simple terms, it tracks where a train trip started and where it ended, "
                "so we can analyze station-level travel patterns."
            ),
            "summary": "OD means origin and destination trip records.",
            "suggestions": [
                "What period does the station data cover?",
                "Which station is the busiest this year?",
                "Show the daily trend for AG07: Masjid Jamek.",
            ],
        }
    return None


def _manual_definition_response(question: str) -> Optional[dict[str, Any]]:
    lower_q = re.sub(r"[^a-z0-9\s']", " ", str(question or "").strip().lower())
    lower_q = re.sub(r"\s+", " ", lower_q).strip()
    if lower_q in {
        "what is lrt",
        "what's lrt",
        "what does lrt mean",
        "define lrt",
    }:
        return {
            "answer": (
                "LRT stands for Light Rail Transit. "
                "In this app, it refers to the urban rail services such as the Kelana Jaya and Ampang lines."
            ),
            "summary": "LRT means Light Rail Transit.",
            "suggestions": [
                "Which LRT line has the highest passenger trips this year?",
                "Show the monthly trend for RAIL_LRT_KJ.",
                "What period does the main ridership data cover?",
            ],
        }
    return None


def _help_response() -> dict[str, Any]:
    return {
        "answer": (
            "You can ask me about overall passenger-trip trends, busiest or lowest modes, "
            "station usage for the loaded Rapid Rail data, comparisons across dates, and what period each dataset covers."
        ),
        "summary": "App capability overview.",
        "suggestions": [
            "Which mode had the highest passenger trips this year?",
            "What is the top 5 station this month?",
            "What period does the station data cover?",
        ],
    }


def _smalltalk_response(
    question: str,
    conversation_context: Optional[str] = None,
) -> dict[str, Any]:
    return {
        "answer": generate_smalltalk_answer(
            question,
            conversation_context=conversation_context,
        ),
        "summary": "Casual chat handled as a chat-first prompt.",
        "suggestions": _generic_question_examples(),
        "intent_family": "smalltalk",
    }


def _unclear_question_response(
    question: str,
    conversation_context: Optional[str] = None,
) -> dict[str, Any]:
    raw = str(question or "").strip()
    normalized = re.sub(r"\s+", " ", raw)
    compact = re.sub(r"[^a-z0-9]+", "", normalized.lower())
    has_digit = any(char.isdigit() for char in normalized)
    single_token = len([token for token in normalized.split(" ") if token]) == 1
    looks_like_random_string = bool(compact) and (
        has_digit
        or single_token
        or len(compact) <= 12
    )
    preview = normalized[:40]
    if len(normalized) > 40:
        preview = f"{preview}..."

    if looks_like_random_string and preview:
        fallback_answer = (
            f'That looks like a random string, "{preview}", not a transport question I can analyze here. '
            "If you meant something specific, rephrase it, or ask me about passenger-trip trends, busiest modes, station comparisons, or data coverage."
        )
    elif preview:
        fallback_answer = (
            f'I am not sure what you meant by "{preview}". '
            "Please rephrase it, or ask me about passenger-trip trends, busiest modes, station comparisons, or data coverage."
        )
    else:
        fallback_answer = (
            "I am not sure what you meant. Please rephrase it, or ask me about passenger-trip trends, busiest modes, "
            "station comparisons, or data coverage."
        )

    return {
        "answer": generate_unknown_answer(
            question,
            conversation_context=conversation_context,
            fallback_text=fallback_answer,
        ),
        "summary": "Clarification requested for unclear input.",
        "suggestions": _generic_question_examples(),
        "intent_family": "unknown",
    }


def _text_only_render_meta() -> dict[str, Any]:
    return {
        "mode": "none",
        "showKpis": False,
        "showCharts": False,
        "showInsights": False,
    }


def _hybrid_coverage_subject(
    question: str,
    classified_subject: str,
    recent_focus_type: str,
) -> str:
    normalized = str(classified_subject or "").strip().lower()
    if normalized == "station_data":
        return "station"
    if normalized == "ridership_data":
        return "headline"

    inferred = _coverage_subject(question)
    if inferred != "both":
        return inferred

    if recent_focus_type in {"station", "station_list"}:
        return "station"
    if recent_focus_type in {"mode", "mode_list"}:
        return "headline"
    return "both"


def _hybrid_soft_intent_response(
    question: str,
    conversation_context: Optional[str],
    recent_focus_type: str,
) -> Optional[dict[str, Any]]:
    intent = classify_chat_intent(question, conversation_context=conversation_context)
    confidence = float(intent.get("confidence", 0.0) or 0.0)
    intent_family = str(intent.get("intent_family", "")).strip().lower()
    shape = str(intent.get("shape", "")).strip().lower()
    needs_visual = bool(intent.get("needs_visual"))
    looks_like_analytics = _looks_like_analytics_request(question)

    if not looks_like_analytics:
        if _looks_like_casual_chat(question):
            smalltalk = _smalltalk_response(
                question,
                conversation_context=conversation_context,
            )
            smalltalk["render_meta"] = _text_only_render_meta()
            return smalltalk

        if intent_family == "smalltalk" and confidence >= 0.30:
            smalltalk = _smalltalk_response(
                question,
                conversation_context=conversation_context,
            )
            smalltalk["render_meta"] = _text_only_render_meta()
            return smalltalk

        if intent_family == "unknown":
            clarification = _unclear_question_response(
                question,
                conversation_context=conversation_context,
            )
            clarification["render_meta"] = _text_only_render_meta()
            return clarification

        if intent_family == "analytics" and confidence < 0.90:
            clarification = _unclear_question_response(
                question,
                conversation_context=conversation_context,
            )
            clarification["summary"] = "Unclear input handled before analytics."
            clarification["render_meta"] = _text_only_render_meta()
            return clarification

    threshold = float(settings.llm.hybrid_intent_confidence_threshold)
    if intent_family in {"smalltalk", "unknown"}:
        threshold = min(threshold, 0.45)

    if confidence < threshold:
        return None

    subject = str(intent.get("subject", "")).strip().lower()

    if intent_family == "data_coverage":
        coverage_subject = _hybrid_coverage_subject(question, subject, recent_focus_type)
        coverage = _data_coverage_response_for_subject(coverage_subject)
        return {
            "answer": str(coverage.get("answer", "")).strip(),
            "summary": str(coverage.get("summary", "")).strip() or "Data coverage overview.",
            "suggestions": coverage.get("suggestions"),
            "start_date": coverage.get("start_date"),
            "end_date": coverage.get("end_date"),
            "scope_label": str(coverage.get("scope_label", "")).strip(),
            "intent_family": "data_coverage",
            "render_meta": _text_only_render_meta(),
        }

    if intent_family == "definition":
        definition = _definition_response(subject)
        if definition:
            definition["intent_family"] = "definition"
            definition["render_meta"] = _text_only_render_meta()
        return definition

    if intent_family == "help":
        help_response = _help_response()
        help_response["intent_family"] = "help"
        help_response["render_meta"] = _text_only_render_meta()
        return help_response

    if intent_family == "smalltalk":
        smalltalk = _smalltalk_response(
            question,
            conversation_context=conversation_context,
        )
        smalltalk["render_meta"] = _text_only_render_meta()
        return smalltalk

    if (
        intent_family == "unknown"
        and not needs_visual
        and shape in {"clarification", "none", "unknown"}
        and not looks_like_analytics
    ):
        clarification = _unclear_question_response(
            question,
            conversation_context=conversation_context,
        )
        clarification["render_meta"] = _text_only_render_meta()
        return clarification

    return None


def _followup_scope_override(session_id: str, question: str) -> Optional[dict[str, str]]:
    if question_has_explicit_date_scope(question):
        return None
    recent = (
        _get_recent_focus_turn(session_id)
        if _is_implicit_trend_followup(question)
        else _get_recent_scope_turn(session_id)
    )
    if not isinstance(recent, dict):
        return None
    start_date = str(recent.get("start_date", "")).strip()
    end_date = str(recent.get("end_date", "")).strip()
    scope_label = str(recent.get("scope_label", "")).strip()
    if not start_date or not end_date:
        return None
    return {
        "start_date": start_date,
        "end_date": end_date,
        "scope_label": scope_label,
    }


def _clarification_suggestions(scope_override: Optional[dict[str, str]] = None) -> list[str]:
    scope_label = str((scope_override or {}).get("scope_label", "")).strip()
    if scope_label:
        return [
            f"Which mode had the highest passenger trips in {scope_label}?",
            f"Show the daily trend for {scope_label}.",
            f"Which mode had the lowest passenger trips in {scope_label}?",
        ]
    return _generic_question_examples()


def _station_question_examples(scope_override: Optional[dict[str, str]] = None) -> list[str]:
    scope_label = str((scope_override or {}).get("scope_label", "")).strip()
    if scope_label:
        return [
            f"Which station is the busiest in {scope_label}?",
            f"Which station has the lowest passenger trips in {scope_label}?",
            "Show the daily trend for AG01: Sentul Timur.",
        ]
    return [
        "Which station is the busiest this year?",
        "Which station has the lowest passenger trips this month?",
        "Show the daily trend for AG01: Sentul Timur.",
    ]


def _build_followup_suggestions(
    question: str,
    sql_result: list[dict[str, Any]],
    used_default_fallback: bool,
) -> list[str]:
    if used_default_fallback or not sql_result:
        return _generic_question_examples()

    lower_q = question.lower()
    first_row = sql_result[0]

    if "RIDERSHIP_DATE" in first_row:
        first_date = str(first_row.get("RIDERSHIP_DATE", "")).strip()
        month_label = format_month_label(first_date)
        requested_station = extract_requested_station(question)
        if asks_month_top_query(question) or asks_month_low_query(question):
            return [
                "What is the daily trend on that month?",
                f"Which mode had the highest passenger trips in {month_label}?",
                f"Compare {month_label} with the previous month.",
            ]
        if requested_station:
            return [
                f"Which station was the busiest during the same period as {requested_station}?",
                f"Which station had the lowest passenger trips in this period?",
                "Compare this period with the previous one.",
            ]
        return [
            "Which month was the busiest in this period?",
            "Which mode had the highest passenger trips in this period?",
            "Can you compare this period with the previous one?",
        ]

    if "STATION_NAME" in first_row:
        station_name = str(first_row.get("STATION_NAME", "that station")).strip() or "that station"
        if any(token in lower_q for token in ["highest", "top", "busiest", "most"]):
            return [
                f"Show the daily trend for {station_name}.",
                "Which station had the lowest passenger trips in the same period?",
                "Which mode had the highest passenger trips in the same period?",
            ]
        if any(token in lower_q for token in ["lowest", "least", "smallest", "weakest"]):
            return [
                f"Show the daily trend for {station_name}.",
                "Which station was the busiest in the same period?",
                "Which mode had the highest passenger trips in the same period?",
            ]
        return [
            "Which station is the busiest this month?",
            "Which station has the lowest passenger trips this month?",
            f"Show the daily trend for {station_name}.",
        ]

    if "MODE_NAME" in first_row:
        mode_name = str(first_row.get("MODE_NAME", "that mode")).strip() or "that mode"
        if any(token in lower_q for token in ["highest", "top", "busiest", "most"]):
            return [
                f"Show the monthly trend for {mode_name}.",
                f"What was the busiest month for {mode_name}?",
                "Which mode had the lowest passenger trips in the same period?",
            ]
        if any(token in lower_q for token in ["lowest", "least", "smallest", "weakest"]):
            return [
                f"Show the monthly trend for {mode_name}.",
                "Which mode had the highest passenger trips in the same period?",
                "Which month was the busiest overall?",
            ]
        return [
            "Which mode had the highest passenger trips this year?",
            "Which mode had the lowest passenger trips this year?",
            "Show the monthly trend for the top mode.",
        ]

    return _generic_question_examples()


def _pick_metric_key(row: dict[str, Any]) -> Optional[str]:
    preferred = ["RIDERSHIP", "TOTAL_RIDERSHIP", "AVG_RIDERSHIP"]
    for key in preferred:
        if key in row:
            return key
    for key, value in row.items():
        if key not in {"MODE_NAME", "STATION_NAME", "RIDERSHIP_DATE"} and isinstance(value, (int, float)):
            return key
    return None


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
            return start.strftime("%Y-%m-%d"), anchor.strftime("%Y-%m-%d"), f"last {count} days ({start.strftime('%d %b %Y')} to {anchor.strftime('%d %b %Y')})"

    week_match = re.search(r"\b(?:last|past)\s+(\d+)\s+weeks?\b", lower_q)
    if week_match:
        count = int(week_match.group(1))
        if count > 0:
            start = anchor - timedelta(days=(count * 7) - 1)
            return start.strftime("%Y-%m-%d"), anchor.strftime("%Y-%m-%d"), f"last {count} weeks ({start.strftime('%d %b %Y')} to {anchor.strftime('%d %b %Y')})"

    month_match = re.search(r"\b(?:last|past)\s+(\d+)\s+months?\b", lower_q)
    if month_match:
        count = int(month_match.group(1))
        if count > 0:
            current_month_start = date(anchor.year, anchor.month, 1)
            end = current_month_start - timedelta(days=1)
            start_month_start = add_months(current_month_start, -count)
            start = date(start_month_start.year, start_month_start.month, 1)
            return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"), f"last {count} months ({start.strftime('%b %Y')} to {end.strftime('%b %Y')})"

    return None


def _relative_scope_dates(question: str) -> Optional[tuple[str, str, str]]:
    lower_q = question.lower()
    date_range = (
        get_rapidrail_od_date_range_cached()
        if question_targets_station_data(question)
        else get_ridership_date_range_cached()
    )
    max_date = date_range.get("max_date")
    if not max_date:
        return None
    anchor = datetime.strptime(max_date, "%Y-%m-%d").date()

    if "today" in lower_q:
        return max_date, max_date, anchor.strftime("%d %b %Y")

    if "yesterday" in lower_q:
        target = anchor - timedelta(days=1)
        iso = target.strftime("%Y-%m-%d")
        return iso, iso, target.strftime("%d %b %Y")

    if "this week" in lower_q:
        start = anchor - timedelta(days=anchor.weekday())
        return start.strftime("%Y-%m-%d"), max_date, f"this week (through {anchor.strftime('%d %b %Y')})"

    if "last week" in lower_q and "last 2 week" not in lower_q and "last two week" not in lower_q:
        end = anchor - timedelta(days=anchor.weekday() + 1)
        start = end - timedelta(days=6)
        return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"), f"last week ({start.strftime('%d %b %Y')} to {end.strftime('%d %b %Y')})"

    if any(token in lower_q for token in ["last 2 weeks", "last 2 week", "last two weeks", "last two week", "past 2 weeks", "past two weeks"]):
        start = anchor - timedelta(days=13)
        return start.strftime("%Y-%m-%d"), max_date, f"last 2 weeks ({start.strftime('%d %b %Y')} to {anchor.strftime('%d %b %Y')})"

    if any(token in lower_q for token in ["last 7 days", "past 7 days"]):
        start = anchor - timedelta(days=6)
        return start.strftime("%Y-%m-%d"), max_date, f"last 7 days ({start.strftime('%d %b %Y')} to {anchor.strftime('%d %b %Y')})"

    if "this month" in lower_q:
        start = date(anchor.year, anchor.month, 1)
        return start.strftime("%Y-%m-%d"), max_date, f"this month (through {anchor.strftime('%d %b %Y')})"

    if "last month" in lower_q:
        year = anchor.year
        month = anchor.month - 1
        if month == 0:
            month = 12
            year -= 1
        start, end = month_bounds(year, month)
        return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"), f"last month ({start.strftime('%b %Y')})"

    if "this quarter" in lower_q:
        quarter_start_month = ((anchor.month - 1) // 3) * 3 + 1
        start = date(anchor.year, quarter_start_month, 1)
        return start.strftime("%Y-%m-%d"), max_date, f"this quarter (through {anchor.strftime('%d %b %Y')})"

    if any(token in lower_q for token in ["this year", "current year", "year to date", "ytd"]):
        start = date(anchor.year, 1, 1)
        return start.strftime("%Y-%m-%d"), max_date, f"{anchor.year} year-to-date (through {anchor.strftime('%d %b %Y')})"

    relative_multi_scope = _relative_multi_period_scope(question, anchor)
    if relative_multi_scope:
        return relative_multi_scope

    relative_year_scope = _relative_year_scope(question, anchor)
    if relative_year_scope:
        return relative_year_scope

    return None


def _infer_scope_dates(question: str, sql_result: list[dict[str, Any]]) -> tuple[Optional[str], Optional[str], Optional[str]]:
    relative_scope = _relative_scope_dates(question)
    if relative_scope:
        return relative_scope

    start_date, end_date = extract_date_bounds(sql_result)
    if start_date and end_date:
        if start_date == end_date and (asks_month_top_query(question) or asks_month_low_query(question)):
            return start_date, end_date, format_month_label(start_date)
        if start_date[:4] == end_date[:4]:
            if start_date == end_date:
                return start_date, end_date, start_date
            return start_date, end_date, f"{start_date} to {end_date}"
        return start_date, end_date, f"{start_date} to {end_date}"

    lower_q = question.lower()
    date_range = (
        get_rapidrail_od_date_range_cached()
        if question_targets_station_data(question)
        else get_ridership_date_range_cached()
    )
    max_date = date_range.get("max_date")

    if max_date and any(token in lower_q for token in ["this year", "current year", "year to date", "ytd"]):
        year = max_date[:4]
        return f"{year}-01-01", max_date, f"{year} year-to-date (through {max_date})"

    years = sorted({int(year) for year in re.findall(r"\b(20\d{2})\b", lower_q)})
    if years:
        if len(years) == 1:
            year = years[0]
            return f"{year}-01-01", f"{year}-12-31", str(year)
        return f"{years[0]}-01-01", f"{years[-1]}-12-31", f"{years[0]} to {years[-1]}"

    return None, None, None


def _build_question_dashboard(
    question: str,
    sql_result: list[dict[str, Any]],
    bundle: dict[str, Any],
) -> dict[str, Any]:
    kpis = bundle["kpis"]
    default_trend = bundle["trend_data"]
    default_mode = bundle["mode_data"]

    def _render_meta(
        mode: str,
        *,
        show_kpis: bool = False,
        show_charts: bool = False,
        show_insights: bool = True,
        primary_stat: Optional[dict[str, str]] = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "mode": mode,
            "showKpis": bool(show_kpis),
            "showCharts": bool(show_charts),
            "showInsights": bool(show_insights),
        }
        if primary_stat:
            payload["primaryStat"] = primary_stat
        return payload

    if not sql_result:
        insights = build_insights(
            trend_data=default_trend,
            mode_data=default_mode,
            item_label="mode",
            ranking_direction="desc",
        )
        return {
            "trend_data": default_trend,
            "mode_data": default_mode,
            "summary": insights.get("summary", ""),
            "insight_items": insights.get("items", []),
            "kpis": {"total_ridership": 0, "top_mode": "N/A"},
            "render_meta": _render_meta("none", show_insights=False),
        }

    first_row = sql_result[0]
    question_l = question.lower()
    trend_grain = requested_trend_grain(question)

    def _format_focus_list(values: list[str]) -> str:
        cleaned = [str(value).strip() for value in values if str(value).strip()]
        if not cleaned:
            return "your selected stations"
        if len(cleaned) == 1:
            return cleaned[0]
        if len(cleaned) == 2:
            return f"{cleaned[0]} and {cleaned[1]}"
        return f"{', '.join(cleaned[:-1])}, and {cleaned[-1]}"

    if "RIDERSHIP_DATE" in first_row:
        metric_key = _pick_metric_key(first_row) or "RIDERSHIP"
        if "STATION_NAME" in first_row:
            ordered_stations: list[str] = []
            seen_stations: set[str] = set()
            totals_by_station: dict[str, float] = {}
            rows_by_date: dict[str, dict[str, float]] = {}

            for row in sql_result:
                station_name = str(row.get("STATION_NAME", "UNKNOWN")).strip() or "UNKNOWN"
                ridership = float(row.get(metric_key, 0) or 0)
                trend_date = str(row.get("RIDERSHIP_DATE", ""))[:10]
                if station_name not in seen_stations:
                    seen_stations.add(station_name)
                    ordered_stations.append(station_name)
                totals_by_station[station_name] = totals_by_station.get(station_name, 0.0) + ridership
                date_bucket = rows_by_date.setdefault(trend_date, {"date": trend_date})
                date_bucket[station_name] = ridership

            trend_data = [rows_by_date[key] for key in sorted(rows_by_date)]
            mode_data = [
                {"mode": station_name, "ridership": totals_by_station.get(station_name, 0.0)}
                for station_name in ordered_stations
            ]
            insights = build_insights(
                trend_data=[],
                mode_data=mode_data,
                item_label="station",
                ranking_direction="desc",
            )
            lead_station = max(mode_data, key=lambda item: float(item.get("ridership", 0) or 0)) if mode_data else None
            trend_kpis = {
                "total_ridership": int(sum(item["ridership"] for item in mode_data)),
                "top_mode": lead_station["mode"] if lead_station else "N/A",
            }
            selected_station_text = _format_focus_list(ordered_stations)
            return {
                "trend_data": trend_data,
                "mode_data": mode_data,
                "summary": f"Showing trend comparison for {selected_station_text}.",
                "insight_items": insights.get("items", []),
                "kpis": trend_kpis,
                "render_meta": _render_meta(
                    "trend_comparison",
                    show_kpis=True,
                    show_charts=True,
                ),
            }

        trend_data = [
            {
                "date": str(row.get("RIDERSHIP_DATE", ""))[:10],
                "ridership": float(row.get(metric_key, 0) or 0),
            }
            for row in sql_result
        ]
        insights = build_insights(
            trend_data=trend_data,
            mode_data=[],
            requested_grain=trend_grain,
            item_label="mode",
            ranking_direction="desc",
        )
        first_date = str(first_row.get("RIDERSHIP_DATE", "")).strip()
        month_label = format_month_label(first_date) or first_date
        requested_mode = extract_requested_mode(question)
        requested_station = extract_requested_station(question)
        trend_kpis = {
            "total_ridership": int(sum(item["ridership"] for item in trend_data)),
            "top_mode": requested_station or requested_mode or "N/A",
        }
        if asks_day_top_query(question):
            return {
                "trend_data": trend_data,
                "mode_data": [],
                "summary": f"Showing busiest day from your query: {format_date_label(first_date) or first_date}",
                "insight_items": [],
                "kpis": trend_kpis,
                "render_meta": _render_meta("trend", show_kpis=True, show_charts=True),
            }
        if asks_day_low_query(question):
            return {
                "trend_data": trend_data,
                "mode_data": [],
                "summary": f"Showing lowest day from your query: {format_date_label(first_date) or first_date}",
                "insight_items": [],
                "kpis": trend_kpis,
                "render_meta": _render_meta("trend", show_kpis=True, show_charts=True),
            }
        if asks_month_top_query(question):
            summary = (
                f"Showing busiest month from your query: {month_label}"
                if month_label
                else "Showing busiest month from your query."
            )
            return {
                "trend_data": trend_data,
                "mode_data": [],
                "summary": summary,
                "insight_items": [],
                "kpis": trend_kpis,
                "render_meta": _render_meta("trend", show_kpis=True, show_charts=True),
            }
        if asks_month_low_query(question):
            summary = (
                f"Showing lowest month from your query: {month_label}"
                if month_label
                else "Showing lowest month from your query."
            )
            return {
                "trend_data": trend_data,
                "mode_data": [],
                "summary": summary,
                "insight_items": [],
                "kpis": trend_kpis,
                "render_meta": _render_meta("trend", show_kpis=True, show_charts=True),
            }
        if requested_station and any(
            token in question_l for token in ["trend", "trending", "over time", "time series", "by date"]
        ):
            return {
                "trend_data": trend_data,
                "mode_data": [],
                "summary": f"Showing station trend for {requested_station}.",
                "insight_items": insights.get("items", []),
                "kpis": trend_kpis,
                "render_meta": _render_meta("trend", show_kpis=True, show_charts=True),
            }
        if requested_mode and any(
            token in question_l for token in ["trend", "trending", "over time", "time series", "by date"]
        ):
            return {
                "trend_data": trend_data,
                "mode_data": [],
                "summary": f"Showing trend for {requested_mode}.",
                "insight_items": insights.get("items", []),
                "kpis": trend_kpis,
                "render_meta": _render_meta("trend", show_kpis=True, show_charts=True),
            }
        return {
            "trend_data": trend_data,
            "mode_data": [],
            "summary": insights.get("summary", "Showing passenger trips trend for your query."),
            "insight_items": insights.get("items", []),
            "kpis": trend_kpis,
            "render_meta": _render_meta("trend", show_kpis=True, show_charts=True),
        }

    if "STATION_NAME" in first_row:
        metric_key = _pick_metric_key(first_row) or "RIDERSHIP"
        mode_data = [
            {
                "mode": row.get("STATION_NAME", "UNKNOWN"),
                "ridership": float(row.get(metric_key, 0) or 0),
            }
            for row in sql_result
        ]
        is_lowest_station_view = any(
            token in question_l for token in ["least", "lowest", "minimum", "less usage"]
        )
        insights = build_insights(
            trend_data=[],
            mode_data=mode_data,
            item_label="station",
            ranking_direction="asc" if is_lowest_station_view else "desc",
        )
        requested_limit = extract_requested_rank_limit(question, default=1)
        station_kpis = {
            "total_ridership": int(sum(item["ridership"] for item in mode_data)),
            "top_mode": mode_data[0]["mode"] if mode_data else "N/A",
        }
        if is_lowest_station_view:
            summary = (
                f"Showing lowest {min(requested_limit, len(mode_data))} stations from your query."
                if mode_data and requested_limit > 1
                else (
                    f"Showing lowest usage station from your query: {mode_data[0]['mode']}"
                    if mode_data
                    else "Showing lowest usage station query result."
                )
            )
        elif any(token in question_l for token in ["busiest", "highest", "top", "most"]):
            summary = (
                f"Showing top {min(requested_limit, len(mode_data))} stations from your query."
                if mode_data and requested_limit > 1
                else (
                    f"Showing busiest station from your query: {mode_data[0]['mode']}"
                    if mode_data
                    else "Showing busiest station query result."
                )
            )
        else:
            summary = insights.get("summary", "Showing station comparison for your query.")
        return {
            "trend_data": [],
            "mode_data": mode_data,
            "summary": summary,
            "insight_items": insights.get("items", []),
            "kpis": station_kpis,
            "render_meta": _render_meta(
                "comparison" if len(mode_data) > 1 else "kpi",
                show_kpis=True,
                show_charts=bool(mode_data),
            ),
        }

    if "MODE_NAME" in first_row:
        metric_key = _pick_metric_key(first_row) or "RIDERSHIP"
        mode_data = [
            {
                "mode": row.get("MODE_NAME", "UNKNOWN"),
                "ridership": float(row.get(metric_key, 0) or 0),
            }
            for row in sql_result
        ]
        is_lowest_mode_view = any(
            token in question_l for token in ["least", "lowest", "minimum", "less usage"]
        )
        insights = build_insights(
            trend_data=[],
            mode_data=mode_data,
            item_label="mode",
            ranking_direction="asc" if is_lowest_mode_view else "desc",
        )
        requested_limit = extract_requested_rank_limit(question, default=1)
        if is_lowest_mode_view:
            summary = (
                f"Showing lowest {min(requested_limit, len(mode_data))} modes from your query."
                if mode_data and requested_limit > 1
                else (
                    f"Showing lowest usage mode from your query: {mode_data[0]['mode']}"
                    if mode_data
                    else "Showing lowest usage mode query result."
                )
            )
        elif any(token in question_l for token in ["busiest", "highest", "top", "most"]):
            summary = (
                f"Showing top {min(requested_limit, len(mode_data))} modes from your query."
                if mode_data and requested_limit > 1
                else (
                    f"Showing top usage mode from your query: {mode_data[0]['mode']}"
                    if mode_data
                    else "Showing top usage mode query result."
                )
            )
        else:
            summary = insights.get("summary", "Showing mode comparison for your query.")
        return {
            "trend_data": [],
            "mode_data": mode_data,
            "summary": summary,
            "insight_items": insights.get("items", []),
            "kpis": {
                "total_ridership": int(sum(item["ridership"] for item in mode_data)),
                "top_mode": mode_data[0]["mode"] if mode_data else kpis.get("top_mode", "N/A"),
            },
            "render_meta": _render_meta(
                "comparison" if len(mode_data) > 1 else "kpi",
                show_kpis=True,
                show_charts=bool(mode_data),
            ),
        }

    scalar_key = next((k for k in first_row.keys() if isinstance(first_row.get(k), (int, float))), None)
    scalar_value = float(first_row.get(scalar_key, 0) or 0) if scalar_key else 0
    summary = (
        f"{scalar_key.replace('_', ' ').title()}: {int(scalar_value):,}"
        if scalar_key
        else "Showing scalar query result."
    )
    return {
        "trend_data": [],
        "mode_data": [],
        "summary": summary,
        "insight_items": [],
        "kpis": {"total_ridership": 0, "top_mode": "N/A"},
        "render_meta": _render_meta(
            "stat",
            show_kpis=False,
            show_charts=False,
            show_insights=False,
            primary_stat={
                "label": scalar_key.replace("_", " ").title() if scalar_key else "Result",
                "value": f"{int(scalar_value):,}",
                "subtext": "For the current query scope",
            },
        ),
    }


def _service_event_insight_items(reasoning_context: Optional[dict[str, Any]]) -> list[str]:
    context = reasoning_context or {}
    events = context.get("service_events") or []
    items: list[str] = []
    for event in events[:2]:
        event_date = str(event.get("EVENT_DATE", "")).strip()
        mode = str(event.get("MODE_NAME", "Rapid KL")).strip() or "Rapid KL"
        event_type = str(event.get("EVENT_TYPE", "Service event")).strip() or "Service event"
        description = str(event.get("DESCRIPTION", "")).strip()
        event_label = format_date_label(event_date) or event_date
        if description:
            items.append(f"Service context: {mode} had a {event_type.lower()} on {event_label}: {description}")
        else:
            items.append(f"Service context: {mode} had a {event_type.lower()} on {event_label}.")
    return items


def _cleanup_sessions() -> None:
    now = time.time()
    with _SESSION_LOCK:
        expired = [
            session_id
            for session_id, payload in _SESSION_MEMORY.items()
            if now - float(payload.get("updated_at", 0)) > _SESSION_TTL_SECONDS
        ]
        for session_id in expired:
            _SESSION_MEMORY.pop(session_id, None)


def _get_or_create_session(session_id: Optional[str]) -> str:
    sid = (session_id or "").strip() or str(uuid.uuid4())
    with _SESSION_LOCK:
        if sid not in _SESSION_MEMORY:
            _SESSION_MEMORY[sid] = {"updated_at": time.time(), "turns": []}
    return sid


def _build_conversation_context(session_id: str) -> str:
    with _SESSION_LOCK:
        payload = _SESSION_MEMORY.get(session_id, {})
        turns = payload.get("turns", [])
        recent = turns[-4:] if isinstance(turns, list) else []
    lines: list[str] = []
    for turn in recent:
        q = str(turn.get("question", "")).strip()
        s = str(turn.get("sql", "")).strip()
        summary = str(turn.get("summary", "")).strip()
        insight_items = turn.get("insight_items", [])
        if q:
            lines.append(f"User: {q}")
        if s:
            lines.append(f"SQL: {s}")
        if summary:
            lines.append(f"Dashboard summary: {summary}")
        if isinstance(insight_items, list):
            for item in insight_items[:4]:
                text = str(item).strip()
                if text:
                    lines.append(f"Dashboard insight: {text}")
    return "\n".join(lines).strip()


def _append_turn(
    session_id: str,
    question: str,
    sql: str,
    answer: str,
    summary: str = "",
    insight_items: Optional[list[str]] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    scope_label: str = "",
    focus_type: str = "",
    focus_value: str = "",
    focus_items: Optional[list[str]] = None,
) -> None:
    with _SESSION_LOCK:
        payload = _SESSION_MEMORY.setdefault(session_id, {"updated_at": time.time(), "turns": []})
        turns = payload.setdefault("turns", [])
        if isinstance(turns, list):
            cleaned_focus_items = [
                str(item).strip()
                for item in (focus_items or [])
                if str(item).strip()
            ]
            turns.append(
                {
                    "question": question,
                    "sql": sql,
                    "answer": answer,
                    "summary": summary,
                    "insight_items": insight_items or [],
                    "start_date": start_date or "",
                    "end_date": end_date or "",
                    "scope_label": scope_label or "",
                    "focus_type": focus_type or "",
                    "focus_value": focus_value or "",
                    "focus_items": cleaned_focus_items,
                    "ts": time.time(),
                }
            )
            if len(turns) > _MAX_SESSION_TURNS:
                del turns[: len(turns) - _MAX_SESSION_TURNS]
        payload["updated_at"] = time.time()


def _build_chat_response(
    session_id: str,
    answer: str,
    *,
    sql: str = "",
    suggestions: Optional[list[str]] = None,
    summary: str = "No insights yet.",
    insight_items: Optional[list[str]] = None,
    scope_label: str = "",
    kpis: Optional[dict[str, Any]] = None,
    trend_data: Optional[list[dict[str, Any]]] = None,
    mode_data: Optional[list[dict[str, Any]]] = None,
    chart_meta: Optional[dict[str, Any]] = None,
    render_meta: Optional[dict[str, Any]] = None,
    intent_family: str = "",
) -> dict[str, Any]:
    safe_kpis = kpis or {"total_ridership": 0, "top_mode": "N/A"}
    safe_trend_data = trend_data or []
    safe_mode_data = mode_data or []
    safe_insight_items = insight_items or []
    safe_chart_meta = chart_meta or {}
    if render_meta:
        safe_render_meta = render_meta
    else:
        total_ridership = safe_kpis.get("total_ridership", 0) or 0
        try:
            has_total = float(total_ridership) > 0
        except (TypeError, ValueError):
            has_total = False
        top_mode = str(safe_kpis.get("top_mode", "") or "").strip()
        has_top_mode = bool(top_mode and top_mode != "N/A")
        has_trend = len(safe_trend_data) > 0
        mode_count = len(safe_mode_data)
        has_summary = bool(str(summary or "").strip())
        has_scope = bool(str(scope_label or "").strip())
        has_insights = bool(safe_insight_items)
        show_kpis = has_total or has_top_mode
        show_insights = has_summary or has_scope or has_insights

        if has_trend and mode_count > 0:
            mode_name = "trend_comparison"
            show_charts = True
        elif has_trend:
            mode_name = "trend"
            show_charts = True
        elif mode_count > 1:
            mode_name = "comparison"
            show_charts = True
        elif mode_count == 1:
            mode_name = "kpi"
            show_charts = False
        elif show_insights:
            mode_name = "summary"
            show_charts = False
        else:
            mode_name = "none"
            show_charts = False

        safe_render_meta = {
            "mode": mode_name,
            "showKpis": bool(show_kpis),
            "showCharts": bool(show_charts),
            "showInsights": bool(show_insights),
        }

    return {
        "session_id": session_id,
        "sql": sql,
        "answer": answer,
        "suggestions": suggestions or [],
        "intentFamily": str(intent_family or "").strip().lower(),
        "insights": {
            "summary": summary,
            "items": safe_insight_items,
            "scopeLabel": scope_label,
        },
        "chart_data": {
            "trendData": safe_trend_data,
            "modeData": safe_mode_data,
        },
        "kpis": safe_kpis,
        "dashboard": {
            "totalRidership": safe_kpis.get("total_ridership", 0),
            "topMode": safe_kpis.get("top_mode", "N/A"),
            "trendData": safe_trend_data,
            "modeData": safe_mode_data,
            "chartMeta": safe_chart_meta,
            "summary": summary,
            "insightItems": safe_insight_items,
            "scopeLabel": scope_label,
            "renderMeta": safe_render_meta,
        },
    }


def _store_and_build_response(
    session_id: str,
    question: str,
    answer: str,
    *,
    sql: str = "",
    suggestions: Optional[list[str]] = None,
    summary: str = "No insights yet.",
    insight_items: Optional[list[str]] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    scope_label: str = "",
    focus_type: str = "",
    focus_value: str = "",
    focus_items: Optional[list[str]] = None,
    kpis: Optional[dict[str, Any]] = None,
    trend_data: Optional[list[dict[str, Any]]] = None,
    mode_data: Optional[list[dict[str, Any]]] = None,
    chart_meta: Optional[dict[str, Any]] = None,
    render_meta: Optional[dict[str, Any]] = None,
    intent_family: str = "",
) -> dict[str, Any]:
    _append_turn(
        session_id,
        question,
        sql,
        answer,
        summary=summary,
        insight_items=insight_items,
        start_date=start_date,
        end_date=end_date,
        scope_label=scope_label,
        focus_type=focus_type,
        focus_value=focus_value,
        focus_items=focus_items,
    )
    return _build_chat_response(
        session_id,
        answer,
        sql=sql,
        suggestions=suggestions,
        summary=summary,
        insight_items=insight_items,
        scope_label=scope_label,
        kpis=kpis,
        trend_data=trend_data,
        mode_data=mode_data,
        chart_meta=chart_meta,
        render_meta=render_meta,
        intent_family=intent_family,
    )


def _get_recent_turn(session_id: str) -> Optional[dict[str, Any]]:
    with _SESSION_LOCK:
        payload = _SESSION_MEMORY.get(session_id, {})
        turns = payload.get("turns", [])
        recent = turns[-1] if isinstance(turns, list) and turns else None
    return recent if isinstance(recent, dict) else None


def _find_recent_turn(
    session_id: str,
    matcher: Callable[[dict[str, Any]], bool],
) -> Optional[dict[str, Any]]:
    with _SESSION_LOCK:
        payload = _SESSION_MEMORY.get(session_id, {})
        turns = payload.get("turns", [])
        if not isinstance(turns, list):
            return None
        for turn in reversed(turns):
            if isinstance(turn, dict) and matcher(turn):
                return turn
    return None


def _get_recent_focus_turn(session_id: str) -> Optional[dict[str, Any]]:
    return _find_recent_turn(
        session_id,
        lambda turn: bool(str(turn.get("focus_type", "")).strip()),
    )


def _get_recent_scope_turn(session_id: str) -> Optional[dict[str, Any]]:
    return _find_recent_turn(
        session_id,
        lambda turn: bool(str(turn.get("start_date", "")).strip() and str(turn.get("end_date", "")).strip()),
    )


def _is_implicit_trend_followup(question: str) -> bool:
    lower_q = str(question or "").strip().lower()
    if not lower_q or question_has_explicit_date_scope(lower_q):
        return False

    grain = requested_trend_grain(lower_q)
    asks_trend = any(
        token in lower_q for token in ["trend", "trending", "over time", "time series", "by date"]
    )
    if not grain and not asks_trend:
        return False

    if extract_requested_mode(lower_q) or extract_requested_station(lower_q):
        return False

    compact = re.sub(r"[^a-z0-9\s]", " ", lower_q)
    compact = re.sub(r"\s+", " ", compact).strip()
    if compact in {"daily", "weekly", "monthly", "biweekly", "bimonthly", "trend"}:
        return True

    markers = [
        "show it",
        "show trend",
        "show the trend",
        "trend for it",
        "trend for that",
        "what about",
        "how about",
        "and ",
        "can you make it",
        "make it",
        "can you show",
    ]
    return any(marker in lower_q for marker in markers)


def _rewrite_followup_question(session_id: str, question: str) -> str:
    if not _is_implicit_trend_followup(question):
        return question

    grain = requested_trend_grain(question)
    recent = _get_recent_focus_turn(session_id)
    if not recent:
        return question

    focus_type = str(recent.get("focus_type", "")).strip().lower()
    focus_value = str(recent.get("focus_value", "")).strip()
    raw_items = recent.get("focus_items", [])
    items = [str(item).strip() for item in raw_items if str(item).strip()] if isinstance(raw_items, list) else []
    if not items and focus_value:
        items = [item.strip() for item in focus_value.split(_FOCUS_LIST_SEPARATOR) if item.strip()]
    if focus_type in {"mode_list", "station_list"} and items:
        joined_items = ", ".join(items)
        if grain:
            return f"show the {grain} trend for {joined_items}"
        return f"show the trend for {joined_items}"
    if focus_type in {"mode", "station"}:
        single_focus = items[0] if items else focus_value
        if single_focus:
            if grain:
                return f"show the {grain} trend for {single_focus}"
            return f"show the trend for {single_focus}"
    if grain:
        return f"show the {grain} trend"
    return "show the trend"


def _get_followup_focus(session_id: str, question: str) -> tuple[str, list[str]]:
    if not _is_implicit_trend_followup(question):
        return "", []

    recent = _get_recent_focus_turn(session_id)
    if not recent:
        return "", []

    focus_type = str(recent.get("focus_type", "")).strip().lower()
    raw_items = recent.get("focus_items", [])
    if isinstance(raw_items, list):
        items = [str(item).strip() for item in raw_items if str(item).strip()]
    else:
        focus_value = str(recent.get("focus_value", "")).strip()
        items = [item.strip() for item in focus_value.split(_FOCUS_LIST_SEPARATOR) if item.strip()]
    return focus_type, items


def _recent_focus(session_id: str) -> tuple[str, list[str]]:
    recent = _get_recent_focus_turn(session_id)
    if not recent:
        return "", []

    focus_type = str(recent.get("focus_type", "")).strip().lower()
    raw_items = recent.get("focus_items", [])
    if isinstance(raw_items, list):
        items = [str(item).strip() for item in raw_items if str(item).strip()]
    else:
        focus_value = str(recent.get("focus_value", "")).strip()
        items = [item.strip() for item in focus_value.split(_FOCUS_LIST_SEPARATOR) if item.strip()]
    return focus_type, items


def _derive_turn_focus(question: str, sql_result: list[dict[str, Any]]) -> tuple[str, str, list[str]]:
    if not sql_result:
        return "", "", []

    first_row = sql_result[0]
    if "STATION_NAME" in first_row:
        stations = []
        seen: set[str] = set()
        for row in sql_result:
            station_name = str(row.get("STATION_NAME", "")).strip()
            if station_name and station_name not in seen:
                seen.add(station_name)
                stations.append(station_name)
        if len(stations) > 1:
            return "station_list", _FOCUS_LIST_SEPARATOR.join(stations), stations
        station_name = str(first_row.get("STATION_NAME", "")).strip()
        return "station", station_name, [station_name] if station_name else []
    if "MODE_NAME" in first_row:
        modes = []
        seen_modes: set[str] = set()
        for row in sql_result:
            mode_name = str(row.get("MODE_NAME", "")).strip()
            if mode_name and mode_name not in seen_modes:
                seen_modes.add(mode_name)
                modes.append(mode_name)
        if len(modes) > 1:
            return "mode_list", _FOCUS_LIST_SEPARATOR.join(modes), modes
        mode_name = str(first_row.get("MODE_NAME", "")).strip()
        return "mode", mode_name, [mode_name] if mode_name else []
    if "RIDERSHIP_DATE" in first_row:
        requested_stations = extract_requested_stations(question)
        if len(requested_stations) > 1:
            return "station_list", _FOCUS_LIST_SEPARATOR.join(requested_stations), requested_stations
        requested_station = requested_stations[0] if requested_stations else None
        if requested_station:
            return "station", requested_station, [requested_station]
        requested_mode = extract_requested_mode(question)
        if requested_mode:
            return "mode", requested_mode, [requested_mode]
    return "", "", []


def _sql_uses_scope_override(sql: str, scope_override: Optional[dict[str, str]]) -> bool:
    if not scope_override:
        return False
    start_date = str(scope_override.get("start_date", "")).strip()
    end_date = str(scope_override.get("end_date", "")).strip()
    stmt = str(sql or "")
    return bool(start_date and end_date and start_date in stmt and end_date in stmt)


@router.post("/chat")
def chat(payload: ChatRequest) -> dict:
    try:
        _cleanup_sessions()
        session_id = _get_or_create_session(payload.session_id)
        conversation_context = _build_conversation_context(session_id)
        effective_question = _rewrite_followup_question(session_id, payload.question)
        followup_focus_type, followup_focus_items = _get_followup_focus(session_id, payload.question)
        recent_focus_type, recent_focus_items = _recent_focus(session_id)
        scope_override = _followup_scope_override(session_id, effective_question)
        requested_rank_count = extract_requested_rank_count(effective_question)
        hybrid_soft_response = _hybrid_soft_intent_response(
            payload.question,
            conversation_context=conversation_context,
            recent_focus_type=recent_focus_type,
        )
        if hybrid_soft_response:
            return _store_and_build_response(
                session_id,
                payload.question,
                str(hybrid_soft_response.get("answer", "")).strip(),
                suggestions=hybrid_soft_response.get("suggestions"),
                summary=str(hybrid_soft_response.get("summary", "")).strip() or "Text response.",
                start_date=hybrid_soft_response.get("start_date"),
                end_date=hybrid_soft_response.get("end_date"),
                scope_label=str(hybrid_soft_response.get("scope_label", "")).strip(),
                render_meta=hybrid_soft_response.get("render_meta"),
                intent_family=str(hybrid_soft_response.get("intent_family", "")).strip().lower(),
            )
        if _is_smalltalk_question(payload.question):
            smalltalk = _smalltalk_response(
                payload.question,
                conversation_context=conversation_context,
            )
            return _store_and_build_response(
                session_id,
                payload.question,
                str(smalltalk.get("answer", "")).strip(),
                suggestions=smalltalk.get("suggestions"),
                summary=str(smalltalk.get("summary", "")).strip() or "Greeting handled.",
                render_meta=_text_only_render_meta(),
                intent_family=str(smalltalk.get("intent_family", "")).strip().lower(),
            )
        if _is_unclear_question(payload.question):
            clarification = _unclear_question_response(
                payload.question,
                conversation_context=conversation_context,
            )
            return _store_and_build_response(
                session_id,
                payload.question,
                str(clarification.get("answer", "")).strip(),
                suggestions=clarification.get("suggestions"),
                summary=str(clarification.get("summary", "")).strip() or "Clarification requested.",
                render_meta=_text_only_render_meta(),
                intent_family=str(clarification.get("intent_family", "")).strip().lower(),
            )
        manual_definition = _manual_definition_response(payload.question)
        if manual_definition:
            return _store_and_build_response(
                session_id,
                payload.question,
                str(manual_definition.get("answer", "")).strip(),
                suggestions=manual_definition.get("suggestions"),
                summary=str(manual_definition.get("summary", "")).strip() or "Definition.",
                render_meta=_text_only_render_meta(),
                intent_family="definition",
            )
        if _is_data_coverage_question(payload.question):
            coverage = _data_coverage_response(payload.question)
            return _store_and_build_response(
                session_id,
                payload.question,
                str(coverage.get("answer", "")).strip(),
                suggestions=coverage.get("suggestions"),
                summary=str(coverage.get("summary", "")).strip() or "Data coverage overview.",
                start_date=coverage.get("start_date"),
                end_date=coverage.get("end_date"),
                scope_label=str(coverage.get("scope_label", "")).strip(),
                render_meta=_text_only_render_meta(),
                intent_family="data_coverage",
            )
        if not _looks_like_analytics_request(payload.question):
            clarification = _unclear_question_response(
                payload.question,
                conversation_context=conversation_context,
            )
            return _store_and_build_response(
                session_id,
                payload.question,
                str(clarification.get("answer", "")).strip(),
                suggestions=clarification.get("suggestions"),
                summary=str(clarification.get("summary", "")).strip() or "Clarification requested.",
                render_meta=_text_only_render_meta(),
                intent_family=str(clarification.get("intent_family", "")).strip().lower(),
            )
        if requested_rank_count and requested_rank_count > MAX_SUPPORTED_RANK_LIMIT:
            scope_label = str((scope_override or {}).get("scope_label", "")).strip()
            answer = (
                f"I can show up to {MAX_SUPPORTED_RANK_LIMIT} items for now. "
                f"Try asking for top {MAX_SUPPORTED_RANK_LIMIT} or lowest {MAX_SUPPORTED_RANK_LIMIT} instead."
            )
            return _store_and_build_response(
                session_id,
                payload.question,
                answer,
                suggestions=[
                    f"What is the top {MAX_SUPPORTED_RANK_LIMIT} station?",
                    f"What is the lowest {MAX_SUPPORTED_RANK_LIMIT} station?",
                    f"Which mode had the top {MAX_SUPPORTED_RANK_LIMIT} passenger trips this year?",
                ],
                summary=f"Ranking limit: up to {MAX_SUPPORTED_RANK_LIMIT} items for now.",
                start_date=(scope_override or {}).get("start_date"),
                end_date=(scope_override or {}).get("end_date"),
                scope_label=scope_label,
            )
        relationship_intent = detect_relationship_intent(effective_question)
        is_station_question = question_targets_station_data(effective_question)
        if (is_station_question or relationship_intent) and question_targets_od_pair_data(effective_question):
            scope_label = str((scope_override or {}).get("scope_label", "")).strip()
            answer = (
                "Station-level support is available, but route or station-pair queries are not wired yet. "
                "Try asking for the busiest station or a daily trend for one station instead."
            )
            clarification_summary = "Clarification needed: station pair and corridor queries are not available yet."
            return _store_and_build_response(
                session_id,
                payload.question,
                answer,
                suggestions=_station_question_examples(scope_override),
                summary=clarification_summary,
                start_date=(scope_override or {}).get("start_date"),
                end_date=(scope_override or {}).get("end_date"),
                scope_label=scope_label,
            )
        if (is_station_question or relationship_intent) and not has_rapidrail_od_data_cached():
            scope_label = str((scope_override or {}).get("scope_label", "")).strip()
            answer = (
                "The app now has a dedicated Rapid Rail station-level query path, but the station dataset has not been loaded into Oracle yet. "
                "You can still ask about mode or line trends right now."
            )
            clarification_summary = "Station dataset is configured but not loaded yet."
            return _store_and_build_response(
                session_id,
                payload.question,
                answer,
                suggestions=_clarification_suggestions(scope_override),
                summary=clarification_summary,
                start_date=(scope_override or {}).get("start_date"),
                end_date=(scope_override or {}).get("end_date"),
                scope_label=scope_label,
            )

        requested_stations: list[str] = []
        requested_station: Optional[str] = None
        if is_station_question or relationship_intent:
            if followup_focus_type in {"station", "station_list"} and followup_focus_items:
                requested_stations = followup_focus_items
            else:
                requested_stations = extract_requested_stations(effective_question)
            if (
                not requested_stations
                and relationship_intent
                and relationship_needs_station(relationship_intent)
                and recent_focus_type == "station"
                and recent_focus_items
            ):
                requested_stations = recent_focus_items[:1]
            if len(requested_stations) == 1:
                requested_station = requested_stations[0]
        if relationship_intent:
            if relationship_needs_station(relationship_intent) and not requested_station:
                scope_label = str((scope_override or {}).get("scope_label", "")).strip()
                answer = (
                    "I can compare a station with the overall rail trend, but I need one station name first. "
                    "Try a station like AG07: Masjid Jamek, or ask which station is busiest first."
                )
                return _store_and_build_response(
                    session_id,
                    payload.question,
                    answer,
                    suggestions=_station_question_examples(scope_override),
                    summary="Clarification needed: please specify one station for the relationship analysis.",
                    start_date=(scope_override or {}).get("start_date"),
                    end_date=(scope_override or {}).get("end_date"),
                    scope_label=scope_label,
                )
            relationship_result = analyze_relationship(
                question=effective_question,
                intent=relationship_intent,
                requested_station=requested_station,
                scope_override=scope_override,
            )
            if relationship_result.get("needs_station"):
                scope_label = str(relationship_result.get("scope_label", "")).strip()
                answer = (
                    "I can compare a station with the overall rail trend, but I need one station name first. "
                    "Try a station like AG07: Masjid Jamek, or ask which station is busiest first."
                )
                return _store_and_build_response(
                    session_id,
                    payload.question,
                    answer,
                    suggestions=_station_question_examples(scope_override),
                    summary="Clarification needed: please specify one station for the relationship analysis.",
                    start_date=(scope_override or {}).get("start_date"),
                    end_date=(scope_override or {}).get("end_date"),
                    scope_label=scope_label,
                )
            return _store_and_build_response(
                session_id,
                payload.question,
                str(relationship_result.get("answer", "")).strip(),
                suggestions=relationship_result.get("suggestions"),
                summary=str(relationship_result.get("summary", "")).strip() or "Relationship analysis completed.",
                insight_items=relationship_result.get("insight_items"),
                start_date=relationship_result.get("start_date"),
                end_date=relationship_result.get("end_date"),
                scope_label=str(relationship_result.get("scope_label", "")).strip(),
                focus_type=str(relationship_result.get("focus_type", "")).strip(),
                focus_value=str(relationship_result.get("focus_value", "")).strip(),
                focus_items=relationship_result.get("focus_items"),
                kpis=relationship_result.get("kpis"),
                trend_data=relationship_result.get("trend_data"),
                mode_data=relationship_result.get("mode_data"),
                chart_meta=relationship_result.get("chart_meta"),
                intent_family="analytics",
            )
        if (
            is_station_question
            and not requested_stations
            and station_question_needs_name_clarification(effective_question, requested_station)
        ):
            scope_label = str((scope_override or {}).get("scope_label", "")).strip()
            answer = (
                "I can answer station trends now, but I need a station name for that question. "
                "Try a station like AG01: Sentul Timur, or ask which station is busiest first."
            )
            clarification_summary = "Clarification needed: please specify one station for the trend question."
            return _store_and_build_response(
                session_id,
                payload.question,
                answer,
                suggestions=_station_question_examples(scope_override),
                summary=clarification_summary,
                start_date=(scope_override or {}).get("start_date"),
                end_date=(scope_override or {}).get("end_date"),
                scope_label=scope_label,
            )

        if is_station_question:
            sql = generate_station_sql(
                effective_question,
                scope_override=scope_override,
                requested_station=requested_station,
                requested_stations=requested_stations,
            )
            sql_result = run_select(sql)
        else:
            sql = generate_sql(
                effective_question,
                conversation_context=conversation_context,
                scope_override=scope_override,
            )
            try:
                sql_result = run_select(sql)
            except ValueError:
                logger.warning("Generated SQL failed guardrails, falling back to rules")
                sql = generate_rule_sql(
                    effective_question,
                    conversation_context=conversation_context,
                    scope_override=scope_override,
                )
                sql_result = run_select(sql)

        dashboard_bundle = get_dashboard_bundle_cached(limit=30, ttl_seconds=60)
        contextual = _build_question_dashboard(
            question=effective_question,
            sql_result=sql_result,
            bundle=dashboard_bundle,
        )
        kpis = contextual["kpis"]
        trend_data = contextual["trend_data"]
        mode_data = contextual["mode_data"]
        summary = contextual["summary"]
        insight_items = contextual["insight_items"]
        render_meta = contextual.get("render_meta")
        focus_type, focus_value, focus_items = _derive_turn_focus(effective_question, sql_result)
        start_date, end_date, scope_label = _infer_scope_dates(effective_question, sql_result)
        if scope_override and _sql_uses_scope_override(sql, scope_override):
            start_date = scope_override.get("start_date") or start_date
            end_date = scope_override.get("end_date") or end_date
            scope_label = scope_override.get("scope_label") or scope_label
        if _is_suggestion_question(payload.question):
            summary = (
                "Limited-data mode: suggestions are directional based on passenger trips and available context."
            )
        reasoning_context = get_reasoning_context(start_date=start_date, end_date=end_date, limit=25)
        service_items = _service_event_insight_items(reasoning_context)
        base_items = list(insight_items or [])
        if service_items:
            insight_items = list(dict.fromkeys([*base_items[:2], *service_items[:2], *base_items[2:]]))[:6]
        else:
            insight_items = base_items[:4]
        answer = generate_answer(
            question=effective_question,
            sql_rows=sql_result,
            kpis=kpis,
            dashboard_context={
                "summary": summary,
                "scope_label": scope_label,
                "trend_data": trend_data,
                "mode_data": mode_data,
            },
            conversation_context=conversation_context,
            reasoning_context=reasoning_context,
        )
        used_default_fallback = (
            False
            if is_station_question
            else is_default_fallback_sql(effective_question, sql, scope_override=scope_override)
        )
        expose_default_fallback = (
            used_default_fallback
            and str(settings.llm.provider or "").strip().lower() != "oci_genai"
        )
        if expose_default_fallback:
            fallback_note = (
                "I could not confidently understand your question, so I used the default SQL for mode comparison. "
                f"SQL used: {sql}."
            )
            answer = f"{fallback_note} {answer}"
            summary = "Fallback query used because the question was unclear: comparing total passenger trips by mode."
            insight_items = [
                "Fallback mode: the question was unclear, so the app used the default mode-comparison query.",
                *[item for item in insight_items if item],
            ][:4]
        suggestions = _build_followup_suggestions(
            question=effective_question,
            sql_result=sql_result,
            used_default_fallback=expose_default_fallback,
        )
        return _store_and_build_response(
            session_id,
            payload.question,
            answer,
            sql=sql,
            suggestions=suggestions,
            summary=summary,
            insight_items=insight_items,
            start_date=start_date,
            end_date=end_date,
            scope_label=scope_label or "",
            focus_type=focus_type,
            focus_value=focus_value,
            focus_items=focus_items,
            kpis=kpis,
            trend_data=trend_data,
            mode_data=mode_data,
            render_meta=render_meta,
            intent_family="analytics",
        )
    except Exception as exc:
        logger.exception("Chat request failed: %s", exc)
        raise HTTPException(status_code=500, detail="Chat processing failed") from exc
