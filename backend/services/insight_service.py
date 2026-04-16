from __future__ import annotations

from collections import defaultdict
from typing import Any

from backend.services.date_utils import format_date_label, parse_date_text


def _format_value(value: float) -> str:
    return f"{int(round(value)):,}"


def _format_pct(value: float) -> str:
    return f"{abs(value):.1f}%"


def _is_daily_series(dated: list[dict[str, Any]]) -> bool:
    unique_dates = sorted({item["parsed_date"].date() for item in dated if item["parsed_date"] is not None})
    if len(unique_dates) < 2:
        return False

    gaps = [(right - left).days for left, right in zip(unique_dates, unique_dates[1:]) if right > left]
    if not gaps:
        return False
    return sum(gaps) / len(gaps) <= 2


def _pluralize(label: str) -> str:
    text = str(label or "").strip()
    if not text:
        return "items"
    if text.endswith("s"):
        return text
    return f"{text}s"


def _build_mode_insights(
    mode_data: list[dict[str, Any]],
    *,
    item_label: str = "mode",
    ranking_direction: str = "desc",
) -> tuple[str | None, list[str]]:
    if not mode_data:
        return None, []

    is_lowest_view = str(ranking_direction or "desc").strip().lower() == "asc"
    ordered = sorted(
        mode_data,
        key=lambda item: float(item.get("ridership", 0) or 0),
        reverse=not is_lowest_view,
    )
    total = sum(float(item.get("ridership", 0) or 0) for item in ordered)
    lead_label = ordered[0].get("mode", "UNKNOWN")
    lead_value = float(ordered[0].get("ridership", 0) or 0)
    lead_share = (lead_value / total * 100.0) if total > 0 else 0.0
    plural_label = _pluralize(item_label)

    if len(ordered) == 1:
        summary = (
            f"{lead_label} is the only {item_label} returned for this query, "
            f"with {_format_value(lead_value)} passenger trips."
        )
        bullets = [
            f"{lead_label} returned {_format_value(lead_value)} passenger trips for this query."
        ]
        return summary, bullets

    if is_lowest_view:
        summary = (
            f"{lead_label} is the lowest returned {item_label}, "
            f"contributing about {lead_share:.1f}% of the passenger trips shown."
        )
        bullets = [
            f"{lead_label} is the lowest returned {item_label} with {_format_value(lead_value)} passenger trips, around {lead_share:.1f}% of the total."
        ]
    else:
        summary = (
            f"{lead_label} is the leading {item_label}, "
            f"contributing about {lead_share:.1f}% of the passenger trips shown."
        )
        bullets = [
            f"{lead_label} leads the comparison with {_format_value(lead_value)} passenger trips, around {lead_share:.1f}% of the total."
        ]

    if len(ordered) >= 2:
        second = ordered[1]
        second_mode = second.get("mode", "UNKNOWN")
        second_value = float(second.get("ridership", 0) or 0)
        gap_pct = ((lead_value - second_value) / second_value * 100.0) if second_value > 0 else 0.0
        gap_value = abs(lead_value - second_value)
        bullets.append(
            f"The gap between {lead_label} and {second_mode} is {_format_value(gap_value)} passenger trips, about {_format_pct(gap_pct)}."
        )

    if len(ordered) >= 3 and total > 0:
        top_three = sum(float(item.get("ridership", 0) or 0) for item in ordered[:3])
        if is_lowest_view:
            bullets.append(
                f"These three lowest {plural_label} account for {(top_three / total) * 100.0:.1f}% of the passenger trips in this view."
            )
        else:
            bullets.append(
                f"The top three {plural_label} account for {(top_three / total) * 100.0:.1f}% of the passenger trips in this view."
            )

    return summary, bullets[:3]


def _build_trend_insights(
    trend_data: list[dict[str, Any]],
    requested_grain: str | None = None,
) -> tuple[str | None, list[str]]:
    if not trend_data:
        return None, []

    normalized: list[dict[str, Any]] = []
    for item in trend_data:
        parsed = parse_date_text(item.get("date"))
        normalized.append(
            {
                "date": item.get("date"),
                "parsed_date": parsed,
                "ridership": float(item.get("ridership", 0) or 0),
            }
        )

    first = normalized[0]
    last = normalized[-1]
    first_value = first["ridership"]
    last_value = last["ridership"]

    if first_value > 0:
        delta_pct = ((last_value - first_value) / first_value) * 100.0
        if delta_pct > 2:
            direction = f"Passenger trips trend upward overall, ending {_format_pct(delta_pct)} above the first period shown."
        elif delta_pct < -2:
            direction = f"Passenger trips soften overall, ending {_format_pct(delta_pct)} below the first period shown."
        else:
            direction = "Passenger trips are broadly stable across the period shown."
    else:
        direction = "Passenger trips are broadly stable across the period shown."

    highest = max(normalized, key=lambda item: item["ridership"])
    lowest = min(normalized, key=lambda item: item["ridership"])
    bullets = [
        f"The highest observed volume is {_format_value(highest['ridership'])} on {format_date_label(highest['date'], 'unknown date')}."
    ]
    bullets.append(
        f"The lowest observed volume is {_format_value(lowest['ridership'])} on {format_date_label(lowest['date'], 'unknown date')}."
    )

    dated = [item for item in normalized if item["parsed_date"] is not None]
    is_daily_series = _is_daily_series(dated)
    if is_daily_series:
        weekday_values = [item["ridership"] for item in dated if item["parsed_date"].weekday() < 5]
        weekend_values = [item["ridership"] for item in dated if item["parsed_date"].weekday() >= 5]
        if weekday_values and weekend_values:
            weekday_avg = sum(weekday_values) / len(weekday_values)
            weekend_avg = sum(weekend_values) / len(weekend_values)
            if weekend_avg > 0:
                weekday_gap = ((weekday_avg - weekend_avg) / weekend_avg) * 100.0
                bullets.append(
                    f"Weekday usage averages {_format_value(weekday_avg)} versus {_format_value(weekend_avg)} on weekends, a {_format_pct(weekday_gap)} difference."
                )

        # Keep daily insight bullets aligned with daily user intent instead of
        # mixing in a second monthly interpretation of the same series.
        if requested_grain == "daily":
            return direction, bullets[:4]

        month_totals: dict[str, float] = defaultdict(float)
        for item in dated:
            month_key = item["parsed_date"].strftime("%b %Y")
            month_totals[month_key] += item["ridership"]
        if len(month_totals) >= 2:
            strongest_month = max(month_totals.items(), key=lambda item: item[1])
            weakest_month = min(month_totals.items(), key=lambda item: item[1])
            bullets.append(
                f"{strongest_month[0]} is the strongest month in this view, while {weakest_month[0]} is the weakest."
            )

    return direction, bullets[:4]


def build_insights(
    trend_data: list[dict[str, Any]],
    mode_data: list[dict[str, Any]],
    requested_grain: str | None = None,
    item_label: str = "mode",
    ranking_direction: str = "desc",
) -> dict[str, Any]:
    if not trend_data and not mode_data:
        return {"summary": "No transport usage data available.", "items": []}

    mode_summary, mode_items = _build_mode_insights(
        mode_data,
        item_label=item_label,
        ranking_direction=ranking_direction,
    )
    trend_summary, trend_items = _build_trend_insights(trend_data, requested_grain=requested_grain)

    if mode_summary and trend_summary:
        summary = f"{mode_summary} {trend_summary}"
    else:
        summary = mode_summary or trend_summary or "Passenger trip distribution is available by mode and by date."

    items: list[str] = []
    items.extend(mode_items)
    items.extend(trend_items)

    deduped_items: list[str] = []
    seen: set[str] = set()
    for item in items:
        normalized = item.strip().lower()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped_items.append(item)

    return {"summary": summary, "items": deduped_items[:4]}
