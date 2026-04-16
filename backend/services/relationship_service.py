from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta
from typing import Any, Optional

from backend.services.date_utils import add_months, iso_date, month_bounds
from backend.services.sql_service import (
    get_rapidrail_od_date_range_cached,
    get_ridership_date_range_cached,
    run_select,
)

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


def detect_relationship_intent(question: str) -> Optional[str]:
    lower_q = str(question or "").strip().lower()
    if not lower_q:
        return None

    if any(
        phrase in lower_q
        for phrase in [
            "most correlated",
            "correlated with",
            "move closest to",
            "most aligned with",
            "most similar to",
            "similar to overall",
        ]
    ):
        return "correlation_ranking"

    if any(
        phrase in lower_q
        for phrase in [
            "which stations explain",
            "what stations explain",
            "which stations drove",
            "what stations drove",
            "dropped the most",
            "rose the most",
            "grew the most",
            "contributed most",
        ]
    ):
        return "station_drivers"

    if any(
        phrase in lower_q
        for phrase in [
            "same direction",
            "move in the same direction",
            "move with",
            "move together",
            "follow the same pattern",
            "related behavior",
        ]
    ):
        return "station_vs_network"

    if "compare" in lower_q and "trend" in lower_q and any(
        token in lower_q for token in ["station", "ridership", "rail usage", "overall"]
    ):
        return "station_vs_network"

    return None


def relationship_needs_station(intent: str) -> bool:
    return intent == "station_vs_network"


def analyze_relationship(
    *,
    question: str,
    intent: str,
    requested_station: Optional[str],
    scope_override: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    scope = _resolve_shared_scope(question, scope_override=scope_override)
    baseline_kind = _baseline_kind(question)

    if intent == "station_vs_network":
        if not requested_station:
            return {
                "needs_station": True,
                "scope_label": scope["scope_label"],
            }
        return _analyze_station_vs_network(
            question=question,
            station_name=requested_station,
            scope=scope,
            baseline_kind=baseline_kind,
        )

    if intent == "station_drivers":
        return _analyze_station_drivers(
            question=question,
            scope=scope,
            baseline_kind=baseline_kind,
        )

    if intent == "correlation_ranking":
        return _analyze_correlation_ranking(
            question=question,
            scope=scope,
            baseline_kind=baseline_kind,
        )

    raise ValueError(f"Unsupported relationship intent: {intent}")


def _baseline_kind(question: str) -> str:
    lower_q = question.lower()
    if any(token in lower_q for token in ["total ridership", "overall ridership", "all transport", "all modes"]):
        return "all"
    return "rail"


def _baseline_label(kind: str) -> str:
    return "Overall Ridership" if kind == "all" else "Overall Rail Usage"


def _shared_date_bounds() -> tuple[date, date]:
    ridership_range = get_ridership_date_range_cached()
    od_range = get_rapidrail_od_date_range_cached()

    ridership_min = datetime.strptime(ridership_range["min_date"], "%Y-%m-%d").date()
    ridership_max = datetime.strptime(ridership_range["max_date"], "%Y-%m-%d").date()
    od_min = datetime.strptime(od_range["min_date"], "%Y-%m-%d").date()
    od_max = datetime.strptime(od_range["max_date"], "%Y-%m-%d").date()

    shared_start = max(ridership_min, od_min)
    shared_end = min(ridership_max, od_max)
    return shared_start, shared_end


def _resolve_shared_scope(
    question: str,
    scope_override: Optional[dict[str, str]] = None,
) -> dict[str, str]:
    shared_start, shared_end = _shared_date_bounds()

    if scope_override and scope_override.get("start_date") and scope_override.get("end_date"):
        start = max(shared_start, datetime.strptime(scope_override["start_date"], "%Y-%m-%d").date())
        end = min(shared_end, datetime.strptime(scope_override["end_date"], "%Y-%m-%d").date())
        if start <= end:
            return {
                "start_date": iso_date(start),
                "end_date": iso_date(end),
                "scope_label": _scope_label_for_bounds(start, end, str(scope_override.get("scope_label", "")).strip()),
            }

    explicit_month = _extract_explicit_month(question, anchor=shared_end)
    if explicit_month:
        start, end, scope_label = explicit_month
        return {
            "start_date": iso_date(max(start, shared_start)),
            "end_date": iso_date(min(end, shared_end)),
            "scope_label": scope_label,
        }

    lower_q = question.lower()
    if any(token in lower_q for token in ["this year", "current year", "year to date", "ytd"]):
        start = max(shared_start, date(shared_end.year, 1, 1))
        return {
            "start_date": iso_date(start),
            "end_date": iso_date(shared_end),
            "scope_label": f"{shared_end.year} year-to-date (through {shared_end.strftime('%d %b %Y')})",
        }

    if "last month" in lower_q:
        month_anchor = date(shared_end.year, shared_end.month, 1) - timedelta(days=1)
        start, end = month_bounds(month_anchor.year, month_anchor.month)
        start = max(start, shared_start)
        end = min(end, shared_end)
        return {
            "start_date": iso_date(start),
            "end_date": iso_date(end),
            "scope_label": f"last month ({start.strftime('%b %Y')})",
        }

    month_count_match = re.search(r"\b(?:last|past)\s+(\d+)\s+months?\b", lower_q)
    if month_count_match:
        count = max(1, int(month_count_match.group(1)))
        current_month_start = date(shared_end.year, shared_end.month, 1)
        end = current_month_start - timedelta(days=1)
        start_month_start = add_months(current_month_start, -count)
        start = max(date(start_month_start.year, start_month_start.month, 1), shared_start)
        end = min(end, shared_end)
        return {
            "start_date": iso_date(start),
            "end_date": iso_date(end),
            "scope_label": f"last {count} months ({start.strftime('%b %Y')} to {end.strftime('%b %Y')})",
        }

    day_count_match = re.search(r"\b(?:last|past)\s+(\d+)\s+days?\b", lower_q)
    if day_count_match:
        count = max(1, int(day_count_match.group(1)))
        start = max(shared_start, shared_end - timedelta(days=count - 1))
        return {
            "start_date": iso_date(start),
            "end_date": iso_date(shared_end),
            "scope_label": f"last {count} days ({start.strftime('%d %b %Y')} to {shared_end.strftime('%d %b %Y')})",
        }

    default_start = max(shared_start, date(shared_end.year, 1, 1))
    return {
        "start_date": iso_date(default_start),
        "end_date": iso_date(shared_end),
        "scope_label": f"{shared_end.year} year-to-date (through {shared_end.strftime('%d %b %Y')})",
    }


def _extract_explicit_month(question: str, anchor: date) -> Optional[tuple[date, date, str]]:
    lower_q = question.lower()
    match = re.search(
        r"\b("
        r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
        r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
        r")\s*(20\d{2})?\b",
        lower_q,
    )
    if not match:
        return None

    month_text, year_text = match.groups()
    month = _MONTH_NAME_TO_NUMBER.get(month_text.lower())
    if not month:
        return None
    year = int(year_text) if year_text else anchor.year
    start, end = month_bounds(year, month)
    return start, end, start.strftime("%b %Y")


def _scope_label_for_bounds(start: date, end: date, fallback: str = "") -> str:
    if start.year == end.year and start.month == 1 and start.day == 1:
        return f"{end.year} year-to-date (through {end.strftime('%d %b %Y')})"
    if start.year == end.year and start.month == end.month and start.day == 1:
        full_month_end = month_bounds(end.year, end.month)[1]
        if end == full_month_end:
            return end.strftime("%b %Y")
    text = str(fallback or "").strip()
    return text or f"{iso_date(start)} to {iso_date(end)}"


def _baseline_daily_rows(start_date: str, end_date: str, baseline_kind: str) -> list[dict[str, Any]]:
    sql = (
        "SELECT TO_CHAR(RIDERSHIP_DATE, 'YYYY-MM-DD') AS RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP "
        "FROM RIDERSHIP "
        "WHERE RIDERSHIP_DATE BETWEEN TO_DATE(:start_date, 'YYYY-MM-DD') AND TO_DATE(:end_date, 'YYYY-MM-DD') "
    )
    if baseline_kind == "rail":
        sql += "AND MODE_NAME LIKE 'RAIL_%' "
    sql += "GROUP BY RIDERSHIP_DATE ORDER BY RIDERSHIP_DATE"
    return run_select(sql, {"start_date": start_date, "end_date": end_date})


def _station_daily_rows(start_date: str, end_date: str, station_name: str) -> list[dict[str, Any]]:
    sql = (
        "SELECT TO_CHAR(RIDERSHIP_DATE, 'YYYY-MM-DD') AS RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP "
        "FROM ("
        "SELECT RIDERSHIP_DATE, RIDERSHIP FROM RIDERSHIP_RAPIDRAIL_OD "
        "WHERE ORIGIN_STATION = :station_name "
        "AND RIDERSHIP_DATE BETWEEN TO_DATE(:start_date, 'YYYY-MM-DD') AND TO_DATE(:end_date, 'YYYY-MM-DD') "
        "UNION ALL "
        "SELECT RIDERSHIP_DATE, RIDERSHIP FROM RIDERSHIP_RAPIDRAIL_OD "
        "WHERE DESTINATION_STATION = :station_name "
        "AND RIDERSHIP_DATE BETWEEN TO_DATE(:start_date, 'YYYY-MM-DD') AND TO_DATE(:end_date, 'YYYY-MM-DD') "
        ") STATION_TRIPS "
        "GROUP BY RIDERSHIP_DATE "
        "ORDER BY RIDERSHIP_DATE"
    )
    return run_select(
        sql,
        {"station_name": station_name, "start_date": start_date, "end_date": end_date},
    )


def _top_station_totals(start_date: str, end_date: str, limit: int) -> list[dict[str, Any]]:
    sql = (
        "SELECT STATION_NAME, SUM(RIDERSHIP) AS RIDERSHIP "
        "FROM ("
        "SELECT ORIGIN_STATION AS STATION_NAME, RIDERSHIP FROM RIDERSHIP_RAPIDRAIL_OD "
        "WHERE UPPER(ORIGIN_STATION) NOT LIKE '%ALL STATIONS%' "
        "AND RIDERSHIP_DATE BETWEEN TO_DATE(:start_date, 'YYYY-MM-DD') AND TO_DATE(:end_date, 'YYYY-MM-DD') "
        "UNION ALL "
        "SELECT DESTINATION_STATION AS STATION_NAME, RIDERSHIP FROM RIDERSHIP_RAPIDRAIL_OD "
        "WHERE UPPER(DESTINATION_STATION) NOT LIKE '%ALL STATIONS%' "
        "AND RIDERSHIP_DATE BETWEEN TO_DATE(:start_date, 'YYYY-MM-DD') AND TO_DATE(:end_date, 'YYYY-MM-DD') "
        ") STATION_TRIPS "
        "GROUP BY STATION_NAME "
        "ORDER BY RIDERSHIP DESC "
        f"FETCH FIRST {int(limit)} ROWS ONLY"
    )
    return run_select(sql, {"start_date": start_date, "end_date": end_date})


def _monthly_baseline_rows(start_date: str, end_date: str, baseline_kind: str) -> list[dict[str, Any]]:
    sql = (
        "SELECT TO_CHAR(TRUNC(RIDERSHIP_DATE, 'MM'), 'YYYY-MM-DD') AS RIDERSHIP_MONTH, SUM(RIDERSHIP) AS RIDERSHIP "
        "FROM RIDERSHIP "
        "WHERE RIDERSHIP_DATE BETWEEN TO_DATE(:start_date, 'YYYY-MM-DD') AND TO_DATE(:end_date, 'YYYY-MM-DD') "
    )
    if baseline_kind == "rail":
        sql += "AND MODE_NAME LIKE 'RAIL_%' "
    sql += "GROUP BY TRUNC(RIDERSHIP_DATE, 'MM') ORDER BY TRUNC(RIDERSHIP_DATE, 'MM')"
    return run_select(sql, {"start_date": start_date, "end_date": end_date})


def _station_period_change_rows(
    prev_start: str,
    prev_end: str,
    target_start: str,
    target_end: str,
) -> list[dict[str, Any]]:
    sql = (
        "SELECT STATION_NAME, "
        "SUM(CASE WHEN RIDERSHIP_DATE BETWEEN TO_DATE(:target_start, 'YYYY-MM-DD') AND TO_DATE(:target_end, 'YYYY-MM-DD') THEN RIDERSHIP ELSE 0 END) AS TARGET_RIDERSHIP, "
        "SUM(CASE WHEN RIDERSHIP_DATE BETWEEN TO_DATE(:prev_start, 'YYYY-MM-DD') AND TO_DATE(:prev_end, 'YYYY-MM-DD') THEN RIDERSHIP ELSE 0 END) AS PREV_RIDERSHIP "
        "FROM ("
        "SELECT RIDERSHIP_DATE, ORIGIN_STATION AS STATION_NAME, RIDERSHIP FROM RIDERSHIP_RAPIDRAIL_OD "
        "WHERE UPPER(ORIGIN_STATION) NOT LIKE '%ALL STATIONS%' "
        "AND RIDERSHIP_DATE BETWEEN TO_DATE(:prev_start, 'YYYY-MM-DD') AND TO_DATE(:target_end, 'YYYY-MM-DD') "
        "UNION ALL "
        "SELECT RIDERSHIP_DATE, DESTINATION_STATION AS STATION_NAME, RIDERSHIP FROM RIDERSHIP_RAPIDRAIL_OD "
        "WHERE UPPER(DESTINATION_STATION) NOT LIKE '%ALL STATIONS%' "
        "AND RIDERSHIP_DATE BETWEEN TO_DATE(:prev_start, 'YYYY-MM-DD') AND TO_DATE(:target_end, 'YYYY-MM-DD') "
        ") STATION_TRIPS "
        "GROUP BY STATION_NAME"
    )
    rows = run_select(
        sql,
        {
            "prev_start": prev_start,
            "prev_end": prev_end,
            "target_start": target_start,
            "target_end": target_end,
        },
    )
    cleaned: list[dict[str, Any]] = []
    for row in rows:
        target_value = float(row.get("TARGET_RIDERSHIP", 0) or 0)
        prev_value = float(row.get("PREV_RIDERSHIP", 0) or 0)
        cleaned.append(
            {
                "station": str(row.get("STATION_NAME", "")).strip(),
                "target_ridership": target_value,
                "prev_ridership": prev_value,
                "change": target_value - prev_value,
            }
        )
    return cleaned


def _analyze_station_vs_network(
    *,
    question: str,
    station_name: str,
    scope: dict[str, str],
    baseline_kind: str,
) -> dict[str, Any]:
    station_rows = _station_daily_rows(scope["start_date"], scope["end_date"], station_name)
    baseline_rows = _baseline_daily_rows(scope["start_date"], scope["end_date"], baseline_kind)
    aligned = _align_daily_series(station_rows, baseline_rows)

    if len(aligned) < 3:
        answer = (
            f"Based on {scope['scope_label']}, I do not have enough overlapping daily data yet to compare "
            f"{station_name} with {_baseline_label(baseline_kind).lower()}."
        )
        return {
            "answer": answer,
            "summary": "Not enough overlapping daily data to compare movement.",
            "insight_items": [],
            "trend_data": [],
            "mode_data": [],
            "kpis": {"total_ridership": 0, "top_mode": station_name},
            "scope_label": scope["scope_label"],
            "focus_type": "station",
            "focus_value": station_name,
            "focus_items": [station_name],
            "start_date": scope["start_date"],
            "end_date": scope["end_date"],
            "chart_meta": {
                "trendTitle": "Indexed Trend Comparison",
                "comparisonTitle": "Scope Totals",
                "comparisonValueName": "Passenger Trips",
            },
        }

    station_values = [item["station_ridership"] for item in aligned]
    baseline_values = [item["baseline_ridership"] for item in aligned]
    correlation = _pearson(station_values, baseline_values)
    direction_match = _direction_match_ratio(station_values, baseline_values)
    relation_text = _relation_text(correlation, direction_match)
    baseline_label = _baseline_label(baseline_kind)

    trend_data = []
    for item in aligned:
        trend_data.append(
            {
                "date": item["date"],
                station_name: _indexed_value(item["station_ridership"], station_values),
                baseline_label: _indexed_value(item["baseline_ridership"], baseline_values),
            }
        )

    station_total = int(round(sum(station_values)))
    baseline_total = int(round(sum(baseline_values)))
    answer = (
        f"Based on {scope['scope_label']}, {station_name} {relation_text} "
        f"{baseline_label.lower()}. The indexed daily trends have a correlation of {correlation:.2f}, "
        f"and they move in the same direction on {direction_match * 100:.0f}% of comparable days. "
        "Use the chart to compare the pattern."
    )
    summary = (
        f"{station_name} {relation_text} {baseline_label.lower()} in this scope."
    )
    insights = [
        f"Movement similarity: correlation {correlation:.2f} across {len(aligned)} aligned daily observations.",
        f"Direction match: the station and network move the same way on {direction_match * 100:.0f}% of comparable days.",
        f"{station_name} recorded {station_total:,} passenger trips in this scope, versus {baseline_total:,} for {baseline_label.lower()}.",
        "Trend lines are indexed to 100 on the first comparable day so you can compare movement, not raw volume.",
    ]
    return {
        "answer": answer,
        "summary": summary,
        "insight_items": insights,
        "trend_data": trend_data,
        "mode_data": [
            {"mode": station_name, "ridership": float(station_total)},
            {"mode": baseline_label, "ridership": float(baseline_total)},
        ],
        "kpis": {"total_ridership": station_total, "top_mode": station_name},
        "scope_label": scope["scope_label"],
        "focus_type": "station",
        "focus_value": station_name,
        "focus_items": [station_name],
        "start_date": scope["start_date"],
        "end_date": scope["end_date"],
        "chart_meta": {
            "trendTitle": "Indexed Trend Comparison",
            "comparisonTitle": "Scope Totals",
            "comparisonValueName": "Passenger Trips",
        },
        "suggestions": [
            f"Which stations are most correlated with {baseline_label.lower()} in this scope?",
            f"Which stations drove the biggest change in {scope['scope_label']}?",
            f"Show the daily trend for {station_name}.",
        ],
    }


def _analyze_station_drivers(
    *,
    question: str,
    scope: dict[str, str],
    baseline_kind: str,
) -> dict[str, Any]:
    period = _resolve_driver_period(question, scope, baseline_kind)
    station_rows = _station_period_change_rows(
        period["prev_start"],
        period["prev_end"],
        period["target_start"],
        period["target_end"],
    )
    asks_drop = any(token in question.lower() for token in ["drop", "dropped", "decrease", "fell", "lowest"])
    filtered = [row for row in station_rows if row["station"]]
    ranked = sorted(filtered, key=lambda row: row["change"], reverse=not asks_drop)

    if asks_drop:
        ranked = [row for row in ranked if row["change"] < 0][:5]
    else:
        ranked = [row for row in ranked if row["change"] > 0][:5]

    if not ranked:
        answer = (
            f"Based on {scope['scope_label']}, I did not find a clear station-level "
            f"{'drop' if asks_drop else 'increase'} for {period['target_label']} compared with {period['prev_label']}."
        )
        return {
            "answer": answer,
            "summary": "No clear station-level driver change found for the selected comparison.",
            "insight_items": [],
            "trend_data": [],
            "mode_data": [],
            "kpis": {"total_ridership": 0, "top_mode": "N/A"},
            "scope_label": scope["scope_label"],
            "focus_type": "",
            "focus_value": "",
            "focus_items": [],
            "start_date": scope["start_date"],
            "end_date": scope["end_date"],
            "chart_meta": {
                "trendTitle": "Network Change",
                "comparisonTitle": "Station Contribution to Change",
                "comparisonValueName": "Passenger Trip Change",
            },
        }

    network_change = int(round(period["target_total"] - period["prev_total"]))
    change_word = "drop" if network_change < 0 else "increase"
    comparison_title = "Station Contribution to Change"
    mode_data = [
        {"mode": row["station"], "ridership": abs(float(row["change"]))}
        for row in ranked
    ]
    trend_data = [
        {"date": period["prev_label"], _baseline_label(baseline_kind): float(period["prev_total"])},
        {"date": period["target_label"], _baseline_label(baseline_kind): float(period["target_total"])},
    ]
    top_station = ranked[0]["station"]
    ranked_text = "; ".join(
        f"{idx}. {row['station']} ({int(round(row['change'])):+,})"
        for idx, row in enumerate(ranked, start=1)
    )
    answer = (
        f"Based on {scope['scope_label']}, the biggest station drivers behind the {change_word} from "
        f"{period['prev_label']} to {period['target_label']} are {ranked_text}. "
        "The bar chart shows the size of each station's contribution to that change."
    )
    summary = (
        f"Top station contributors to the {change_word} from {period['prev_label']} to {period['target_label']}."
    )
    insights = [
        f"{_baseline_label(baseline_kind)} changed by {network_change:+,} passenger trips between {period['prev_label']} and {period['target_label']}.",
        f"{top_station} is the strongest station-level contributor in this comparison.",
        "Contribution bars show absolute passenger trip change by station for the selected month-to-month shift.",
    ]
    return {
        "answer": answer,
        "summary": summary,
        "insight_items": insights,
        "trend_data": trend_data,
        "mode_data": mode_data,
        "kpis": {"total_ridership": abs(network_change), "top_mode": top_station},
        "scope_label": scope["scope_label"],
        "focus_type": "station_list",
        "focus_value": " || ".join(row["station"] for row in ranked),
        "focus_items": [row["station"] for row in ranked],
        "start_date": scope["start_date"],
        "end_date": scope["end_date"],
        "chart_meta": {
            "trendTitle": "Network Change",
            "comparisonTitle": comparison_title,
            "comparisonValueName": "Passenger Trip Change",
        },
        "suggestions": [
            f"Show the trend for {top_station}.",
            "Which stations are most correlated with overall rail usage this year?",
            "Does this top station move in the same direction as overall rail usage?",
        ],
    }


def _analyze_correlation_ranking(
    *,
    question: str,
    scope: dict[str, str],
    baseline_kind: str,
) -> dict[str, Any]:
    top_station_rows = _top_station_totals(scope["start_date"], scope["end_date"], limit=5)
    baseline_rows = _baseline_daily_rows(scope["start_date"], scope["end_date"], baseline_kind)
    baseline_map = {
        str(row.get("RIDERSHIP_DATE", "")).strip(): float(row.get("RIDERSHIP", 0) or 0)
        for row in baseline_rows
    }

    ranked: list[dict[str, Any]] = []
    top_stations: list[str] = []
    for row in top_station_rows:
        station_name = str(row.get("STATION_NAME", "")).strip()
        if not station_name:
            continue
        top_stations.append(station_name)
        station_rows = _station_daily_rows(scope["start_date"], scope["end_date"], station_name)
        aligned = _align_daily_series(
            station_rows,
            [{"RIDERSHIP_DATE": key, "RIDERSHIP": value} for key, value in baseline_map.items()],
        )
        if len(aligned) < 3:
            continue
        station_values = [item["station_ridership"] for item in aligned]
        baseline_values = [item["baseline_ridership"] for item in aligned]
        ranked.append(
            {
                "station": station_name,
                "score": _pearson(station_values, baseline_values),
                "total": float(row.get("RIDERSHIP", 0) or 0),
            }
        )

    ranked.sort(key=lambda item: item["score"], reverse=True)
    ranked = ranked[:5]
    if not ranked:
        answer = (
            f"Based on {scope['scope_label']}, I do not have enough overlapping daily data yet to rank station movement "
            f"against {_baseline_label(baseline_kind).lower()}."
        )
        return {
            "answer": answer,
            "summary": "Not enough overlapping daily data to rank movement similarity.",
            "insight_items": [],
            "trend_data": [],
            "mode_data": [],
            "kpis": {"total_ridership": 0, "top_mode": "N/A"},
            "scope_label": scope["scope_label"],
            "focus_type": "",
            "focus_value": "",
            "focus_items": [],
            "start_date": scope["start_date"],
            "end_date": scope["end_date"],
            "chart_meta": {
                "trendTitle": "Indexed Trend Comparison",
                "comparisonTitle": "Correlation Ranking",
                "comparisonValueName": "Correlation x100",
            },
        }

    baseline_label = _baseline_label(baseline_kind)
    ranked_text = "; ".join(
        f"{idx}. {item['station']} ({item['score']:.2f})"
        for idx, item in enumerate(ranked, start=1)
    )
    top_three = [item["station"] for item in ranked[:3]]
    baseline_daily = _baseline_daily_rows(scope["start_date"], scope["end_date"], baseline_kind)
    trend_dates = {
        str(row.get("RIDERSHIP_DATE", "")).strip(): {baseline_label: float(row.get("RIDERSHIP", 0) or 0)}
        for row in baseline_daily
    }
    baseline_values = [float(row.get("RIDERSHIP", 0) or 0) for row in baseline_daily]
    for date_key, row in zip(trend_dates.keys(), baseline_daily):
        trend_dates[date_key][baseline_label] = _indexed_value(float(row.get("RIDERSHIP", 0) or 0), baseline_values)
    for station_name in top_three:
        station_rows = _station_daily_rows(scope["start_date"], scope["end_date"], station_name)
        station_map = {
            str(row.get("RIDERSHIP_DATE", "")).strip(): float(row.get("RIDERSHIP", 0) or 0)
            for row in station_rows
        }
        station_values = list(station_map.values())
        for date_key, payload in trend_dates.items():
            if date_key in station_map:
                payload[station_name] = _indexed_value(station_map[date_key], station_values)
    trend_data = [{"date": key, **payload} for key, payload in sorted(trend_dates.items())]
    mode_data = [
        {"mode": item["station"], "ridership": round(item["score"] * 100, 1)}
        for item in ranked
    ]
    answer = (
        f"Based on {scope['scope_label']}, the stations that move most like {baseline_label.lower()} are {ranked_text}. "
        "Use the chart to compare the top aligned station patterns against the overall trend."
    )
    summary = f"Top stations ranked by movement similarity to {baseline_label.lower()}."
    insights = [
        "The bar chart shows correlation score multiplied by 100, where higher means the station moves more like the overall trend.",
        f"{ranked[0]['station']} is the most aligned station in this scope with a score of {ranked[0]['score']:.2f}.",
        "Trend lines are indexed to 100 on the first comparable day so you can compare movement, not raw volume.",
    ]
    return {
        "answer": answer,
        "summary": summary,
        "insight_items": insights,
        "trend_data": trend_data,
        "mode_data": mode_data,
        "kpis": {"total_ridership": 0, "top_mode": ranked[0]["station"]},
        "scope_label": scope["scope_label"],
        "focus_type": "station_list",
        "focus_value": " || ".join(item["station"] for item in ranked),
        "focus_items": [item["station"] for item in ranked],
        "start_date": scope["start_date"],
        "end_date": scope["end_date"],
        "chart_meta": {
            "trendTitle": "Indexed Trend Comparison",
            "comparisonTitle": "Correlation Ranking",
            "comparisonValueName": "Correlation x100",
        },
        "suggestions": [
            f"Show the trend for {ranked[0]['station']}.",
            f"Does {ranked[0]['station']} move in the same direction as {baseline_label.lower()}?",
            "Which stations drove the latest increase?",
        ],
    }


def _align_daily_series(
    station_rows: list[dict[str, Any]],
    baseline_rows: list[dict[str, Any]],
) -> list[dict[str, float | str]]:
    station_map = {
        str(row.get("RIDERSHIP_DATE", "")).strip(): float(row.get("RIDERSHIP", 0) or 0)
        for row in station_rows
        if str(row.get("RIDERSHIP_DATE", "")).strip()
    }
    baseline_map = {
        str(row.get("RIDERSHIP_DATE", "")).strip(): float(row.get("RIDERSHIP", 0) or 0)
        for row in baseline_rows
        if str(row.get("RIDERSHIP_DATE", "")).strip()
    }
    common_dates = sorted(set(station_map).intersection(baseline_map))
    return [
        {
            "date": date_key,
            "station_ridership": station_map[date_key],
            "baseline_ridership": baseline_map[date_key],
        }
        for date_key in common_dates
    ]


def _indexed_value(value: float, series: list[float]) -> float:
    base = next((item for item in series if item > 0), 0.0)
    if base <= 0:
        return 0.0
    return round((value / base) * 100.0, 2)


def _pearson(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or len(left) < 2:
        return 0.0

    left_mean = sum(left) / len(left)
    right_mean = sum(right) / len(right)
    numerator = sum((lx - left_mean) * (rx - right_mean) for lx, rx in zip(left, right))
    left_denom = math.sqrt(sum((lx - left_mean) ** 2 for lx in left))
    right_denom = math.sqrt(sum((rx - right_mean) ** 2 for rx in right))
    if left_denom == 0 or right_denom == 0:
        return 0.0
    return numerator / (left_denom * right_denom)


def _direction_match_ratio(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or len(left) < 2:
        return 0.0

    matches = 0
    comparisons = 0
    for idx in range(1, len(left)):
        left_delta = left[idx] - left[idx - 1]
        right_delta = right[idx] - right[idx - 1]
        if left_delta == 0 and right_delta == 0:
            continue
        comparisons += 1
        if (left_delta >= 0 and right_delta >= 0) or (left_delta <= 0 and right_delta <= 0):
            matches += 1
    if comparisons == 0:
        return 0.0
    return matches / comparisons


def _relation_text(correlation: float, direction_match: float) -> str:
    if correlation >= 0.75 and direction_match >= 0.6:
        return "moves closely with"
    if correlation >= 0.45 and direction_match >= 0.55:
        return "generally moves with"
    if correlation <= -0.3:
        return "often moves differently from"
    return "shows a mixed relationship with"


def _resolve_driver_period(
    question: str,
    scope: dict[str, str],
    baseline_kind: str,
) -> dict[str, Any]:
    explicit_month = _extract_explicit_month(
        question,
        anchor=datetime.strptime(scope["end_date"], "%Y-%m-%d").date(),
    )
    if explicit_month:
        target_start, target_end, target_label = explicit_month
        previous_month_end = target_start - timedelta(days=1)
        prev_start, prev_end = month_bounds(previous_month_end.year, previous_month_end.month)
    else:
        monthly_rows = _monthly_baseline_rows(scope["start_date"], scope["end_date"], baseline_kind)
        if len(monthly_rows) < 2:
            target_start = datetime.strptime(scope["start_date"], "%Y-%m-%d").date()
            target_end = datetime.strptime(scope["end_date"], "%Y-%m-%d").date()
            previous_month_end = target_start - timedelta(days=1)
            prev_start, prev_end = month_bounds(previous_month_end.year, previous_month_end.month)
            return {
                "prev_start": iso_date(prev_start),
                "prev_end": iso_date(prev_end),
                "target_start": iso_date(target_start),
                "target_end": iso_date(target_end),
                "prev_label": prev_start.strftime("%b %Y"),
                "target_label": target_start.strftime("%b %Y"),
                "prev_total": 0.0,
                "target_total": 0.0,
            }
        deltas: list[dict[str, Any]] = []
        for prev_row, target_row in zip(monthly_rows, monthly_rows[1:]):
            prev_value = float(prev_row.get("RIDERSHIP", 0) or 0)
            target_value = float(target_row.get("RIDERSHIP", 0) or 0)
            deltas.append(
                {
                    "prev_start": str(prev_row.get("RIDERSHIP_MONTH", ""))[:10],
                    "target_start": str(target_row.get("RIDERSHIP_MONTH", ""))[:10],
                    "change": target_value - prev_value,
                    "prev_total": prev_value,
                    "target_total": target_value,
                }
            )
        asks_drop = any(token in question.lower() for token in ["drop", "dropped", "decrease", "fell", "lowest"])
        selected = min(deltas, key=lambda item: item["change"]) if asks_drop else max(deltas, key=lambda item: item["change"])
        prev_start = datetime.strptime(selected["prev_start"], "%Y-%m-%d").date()
        target_start = datetime.strptime(selected["target_start"], "%Y-%m-%d").date()
        prev_end = month_bounds(prev_start.year, prev_start.month)[1]
        target_end = month_bounds(target_start.year, target_start.month)[1]
        target_label = target_start.strftime("%b %Y")
        prev_label = prev_start.strftime("%b %Y")
        return {
            "prev_start": iso_date(prev_start),
            "prev_end": iso_date(prev_end),
            "target_start": iso_date(target_start),
            "target_end": iso_date(target_end),
            "prev_label": prev_label,
            "target_label": target_label,
            "prev_total": selected["prev_total"],
            "target_total": selected["target_total"],
        }

    baseline_rows = _monthly_baseline_rows(iso_date(prev_start), iso_date(target_end), baseline_kind)
    totals_by_month = {
        str(row.get("RIDERSHIP_MONTH", ""))[:10]: float(row.get("RIDERSHIP", 0) or 0)
        for row in baseline_rows
    }
    prev_key = iso_date(prev_start)
    target_key = iso_date(target_start)
    return {
        "prev_start": iso_date(prev_start),
        "prev_end": iso_date(prev_end),
        "target_start": iso_date(target_start),
        "target_end": iso_date(target_end),
        "prev_label": prev_start.strftime("%b %Y"),
        "target_label": target_label,
        "prev_total": totals_by_month.get(prev_key, 0.0),
        "target_total": totals_by_month.get(target_key, 0.0),
    }
