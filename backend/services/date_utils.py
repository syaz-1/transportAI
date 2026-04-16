from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional

DATE_PARSE_FORMATS = (
    "%Y-%m-%d",
    "%Y-%m-%dT%H:%M:%S",
    "%d-%b-%y",
    "%d-%b-%Y",
)


def parse_date_text(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None

    for fmt in DATE_PARSE_FORMATS:
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    return None


def extract_date_bounds(
    rows: list[dict[str, Any]],
    key: str = "RIDERSHIP_DATE",
) -> tuple[Optional[str], Optional[str]]:
    dates: list[str] = []
    for row in rows:
        parsed = parse_date_text(row.get(key))
        if parsed is not None:
            dates.append(parsed.strftime("%Y-%m-%d"))
    if not dates:
        return None, None
    return min(dates), max(dates)


def format_date_label(value: Any, default: str = "") -> str:
    parsed = parse_date_text(value)
    if parsed is None:
        return str(value or default).strip()
    return parsed.strftime("%d %b %Y")


def format_month_label(value: Any, default: str = "") -> str:
    parsed = parse_date_text(value)
    if parsed is None:
        return str(value or default).strip()
    return parsed.strftime("%b %Y")


def last_day_of_month(year: int, month: int) -> int:
    if month == 2:
        return 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28
    if month in {4, 6, 9, 11}:
        return 30
    return 31


def month_bounds(year: int, month: int) -> tuple[date, date]:
    start = date(year, month, 1)
    end = date(year, month, last_day_of_month(year, month))
    return start, end


def add_months(value: date, months: int) -> date:
    total_months = (value.year * 12 + (value.month - 1)) + months
    year = total_months // 12
    month = total_months % 12 + 1
    day = min(value.day, last_day_of_month(year, month))
    return date(year, month, day)


def iso_date(value: date) -> str:
    return value.strftime("%Y-%m-%d")


def display_date(value: date) -> str:
    return value.strftime("%d %b %Y")
