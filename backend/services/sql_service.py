import re
import threading
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from backend.db.connection import get_connection

ALLOWED_SELECT_TABLES = {
    "RIDERSHIP",
    "RIDERSHIP_RAPIDRAIL_OD",
    "DUAL",
}
TABLE_REFERENCE_PATTERN = re.compile(r"\b(?:from|join)\s+([A-Z0-9_$.]+)", re.IGNORECASE)
DISALLOWED_SQL_PATTERN = re.compile(
    r"\b(insert|update|delete|merge|drop|truncate|alter|create|grant|revoke)\b",
    re.IGNORECASE,
)

_DASHBOARD_CACHE_LOCK = threading.Lock()
_DASHBOARD_CACHE: dict[Any, dict[str, Any]] = {}
_DATE_RANGE_CACHE_LOCK = threading.Lock()
_DATE_RANGE_CACHE: dict[Any, dict[str, Any]] = {}
_TABLE_ROWS_CACHE_LOCK = threading.Lock()
_TABLE_ROWS_CACHE: dict[str, dict[str, Any]] = {}
_TABLE_DATE_RANGE_CACHE_LOCK = threading.Lock()
_TABLE_DATE_RANGE_CACHE: dict[str, dict[str, Any]] = {}
_STATION_NAMES_CACHE_LOCK = threading.Lock()
_STATION_NAMES_CACHE: dict[Any, dict[str, Any]] = {}
_REASONING_CONTEXT_CACHE_LOCK = threading.Lock()
_REASONING_CONTEXT_CACHE: dict[Any, dict[str, Any]] = {}


def _normalize_table_name(table_name: str) -> str:
    normalized = str(table_name or "").strip().upper()
    if normalized not in {"RIDERSHIP", "RIDERSHIP_RAPIDRAIL_OD"}:
        raise ValueError(f"Unsupported table name: {table_name}")
    return normalized


def _cache_get(
    cache: dict[Any, dict[str, Any]],
    lock: threading.Lock,
    key: Any,
) -> Any:
    now = time.time()
    with lock:
        cached = cache.get(key)
        if cached and cached.get("payload") is not None and now < float(cached.get("expires_at", 0)):
            return cached["payload"]
    return None


def _cache_set(
    cache: dict[Any, dict[str, Any]],
    lock: threading.Lock,
    key: Any,
    payload: Any,
    ttl_seconds: int,
) -> None:
    with lock:
        cache[key] = {
            "payload": payload,
            "expires_at": time.time() + max(1, int(ttl_seconds)),
        }


def _extract_table_references(sql: str) -> set[str]:
    tables: set[str] = set()
    for raw in TABLE_REFERENCE_PATTERN.findall(sql or ""):
        identifier = str(raw or "").strip().rstrip(",)")
        if not identifier or identifier.startswith("("):
            continue
        tables.add(identifier.split(".")[-1].upper())
    return tables


def validate_readonly_sql(sql: str) -> None:
    stripped = sql.strip()
    if not stripped.lower().startswith("select"):
        raise ValueError("Only SELECT statements are allowed")
    if DISALLOWED_SQL_PATTERN.search(stripped):
        raise ValueError("Only read-only SQL is allowed")
    tables = _extract_table_references(stripped)
    if not tables:
        raise ValueError("SQL must reference an allowed table")
    disallowed = tables.difference(ALLOWED_SELECT_TABLES)
    if disallowed:
        raise ValueError(f"SQL references unsupported tables: {sorted(disallowed)}")


def _serialize(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _normalize_sql(sql: str) -> str:
    stmt = str(sql or "").strip()
    if not stmt:
        raise ValueError("SQL text cannot be empty")
    if stmt.endswith(";"):
        stmt = stmt[:-1].strip()
    return stmt


def _cursor_to_rows(cursor) -> list[dict[str, Any]]:
    if not cursor.description:
        return []

    columns = [str(column[0]) for column in cursor.description]
    rows: list[dict[str, Any]] = []
    for values in cursor.fetchall():
        row = {
            columns[idx]: _serialize(value)
            for idx, value in enumerate(values)
        }
        rows.append(row)
    return rows


def _run_query(
    sql: str,
    binds: Optional[dict[str, Any]] = None,
    *,
    validate_sql: bool = True,
) -> list[dict[str, Any]]:
    stmt = _normalize_sql(sql)
    if validate_sql:
        validate_readonly_sql(stmt)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(stmt, binds or {})
        return _cursor_to_rows(cursor)
    finally:
        cursor.close()
        conn.close()


def _run_queries(
    statements: list[tuple[str, Optional[dict[str, Any]], bool]],
) -> list[list[dict[str, Any]]]:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        results: list[list[dict[str, Any]]] = []
        for sql, binds, validate_sql in statements:
            stmt = _normalize_sql(sql)
            if validate_sql:
                validate_readonly_sql(stmt)
            cursor.execute(stmt, binds or {})
            results.append(_cursor_to_rows(cursor))
        return results
    finally:
        cursor.close()
        conn.close()


def run_select(sql: str, binds: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
    return _run_query(sql, binds=binds, validate_sql=True)


def get_kpis() -> dict[str, Any]:
    total_sql = "SELECT NVL(SUM(RIDERSHIP), 0) AS TOTAL_RIDERSHIP FROM RIDERSHIP"
    mode_sql = (
        "SELECT MODE_NAME, SUM(RIDERSHIP) AS RIDERSHIP "
        "FROM RIDERSHIP "
        "GROUP BY MODE_NAME "
        "ORDER BY RIDERSHIP DESC "
        "FETCH FIRST 1 ROWS ONLY"
    )

    total_rows = run_select(total_sql)
    mode_rows = run_select(mode_sql)

    total = total_rows[0].get("TOTAL_RIDERSHIP", 0) if total_rows else 0
    top_mode = mode_rows[0].get("MODE_NAME", "N/A") if mode_rows else "N/A"
    return {"total_ridership": total, "top_mode": top_mode}


def get_trend_data(limit: int = 30) -> list[dict[str, Any]]:
    sql = (
        "SELECT RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP "
        "FROM RIDERSHIP "
        "GROUP BY RIDERSHIP_DATE "
        "ORDER BY RIDERSHIP_DATE DESC "
        f"FETCH FIRST {int(limit)} ROWS ONLY"
    )
    rows = run_select(sql)
    rows.reverse()
    return [
        {
            "date": str(row.get("RIDERSHIP_DATE", ""))[:10],
            "ridership": float(row.get("RIDERSHIP", 0) or 0),
        }
        for row in rows
    ]


def get_mode_data() -> list[dict[str, Any]]:
    sql = (
        "SELECT MODE_NAME, SUM(RIDERSHIP) AS RIDERSHIP "
        "FROM RIDERSHIP "
        "GROUP BY MODE_NAME "
        "ORDER BY RIDERSHIP DESC"
    )
    rows = run_select(sql)
    return [
        {
            "mode": row.get("MODE_NAME", "UNKNOWN"),
            "ridership": float(row.get("RIDERSHIP", 0) or 0),
        }
        for row in rows
    ]


def get_dashboard_bundle(limit: int = 30) -> dict[str, Any]:
    result_sets = _run_queries(
        [
            ("SELECT NVL(SUM(RIDERSHIP), 0) AS TOTAL_RIDERSHIP FROM RIDERSHIP", None, True),
            (
                "SELECT MODE_NAME, SUM(RIDERSHIP) AS RIDERSHIP "
                "FROM RIDERSHIP "
                "GROUP BY MODE_NAME "
                "ORDER BY RIDERSHIP DESC "
                "FETCH FIRST 1 ROWS ONLY",
                None,
                True,
            ),
            (
                "SELECT RIDERSHIP_DATE, SUM(RIDERSHIP) AS RIDERSHIP "
                "FROM RIDERSHIP "
                "GROUP BY RIDERSHIP_DATE "
                "ORDER BY RIDERSHIP_DATE DESC "
                f"FETCH FIRST {int(limit)} ROWS ONLY",
                None,
                True,
            ),
            (
                "SELECT MODE_NAME, SUM(RIDERSHIP) AS RIDERSHIP "
                "FROM RIDERSHIP "
                "GROUP BY MODE_NAME "
                "ORDER BY RIDERSHIP DESC",
                None,
                True,
            ),
        ]
    )
    if len(result_sets) < 4:
        raise RuntimeError("Dashboard query returned incomplete result sets")

    total_rows, top_mode_rows, trend_rows, mode_rows = result_sets

    kpis = {
        "total_ridership": total_rows[0].get("TOTAL_RIDERSHIP", 0) if total_rows else 0,
        "top_mode": top_mode_rows[0].get("MODE_NAME", "N/A") if top_mode_rows else "N/A",
    }
    trend_data = [
        {
            "date": str(row.get("RIDERSHIP_DATE", ""))[:10],
            "ridership": float(row.get("RIDERSHIP", 0) or 0),
        }
        for row in trend_rows
    ]
    trend_data.reverse()
    mode_data = [
        {
            "mode": row.get("MODE_NAME", "UNKNOWN"),
            "ridership": float(row.get("RIDERSHIP", 0) or 0),
        }
        for row in mode_rows
    ]

    return {"kpis": kpis, "trend_data": trend_data, "mode_data": mode_data}


def get_dashboard_bundle_cached(limit: int = 30, ttl_seconds: int = 60) -> dict[str, Any]:
    cache_key = int(limit)
    cached = _cache_get(_DASHBOARD_CACHE, _DASHBOARD_CACHE_LOCK, cache_key)
    if cached is not None:
        return cached

    payload = get_dashboard_bundle(limit=limit)
    _cache_set(_DASHBOARD_CACHE, _DASHBOARD_CACHE_LOCK, cache_key, payload, ttl_seconds)
    return payload


def get_ridership_date_range_cached(ttl_seconds: int = 300) -> dict[str, Optional[str]]:
    cached = _cache_get(_DATE_RANGE_CACHE, _DATE_RANGE_CACHE_LOCK, "RIDERSHIP")
    if cached is not None:
        return cached

    rows = run_select(
        "SELECT TO_CHAR(MIN(RIDERSHIP_DATE), 'YYYY-MM-DD') AS MIN_DATE, "
        "TO_CHAR(MAX(RIDERSHIP_DATE), 'YYYY-MM-DD') AS MAX_DATE "
        "FROM RIDERSHIP"
    )
    payload = {
        "min_date": rows[0].get("MIN_DATE") if rows else None,
        "max_date": rows[0].get("MAX_DATE") if rows else None,
    }
    _cache_set(_DATE_RANGE_CACHE, _DATE_RANGE_CACHE_LOCK, "RIDERSHIP", payload, ttl_seconds)
    return payload


def get_table_date_range_cached(table_name: str, ttl_seconds: int = 300) -> dict[str, Optional[str]]:
    normalized_table = _normalize_table_name(table_name)
    if normalized_table == "RIDERSHIP":
        return get_ridership_date_range_cached(ttl_seconds=ttl_seconds)

    cached = _cache_get(_TABLE_DATE_RANGE_CACHE, _TABLE_DATE_RANGE_CACHE_LOCK, normalized_table)
    if cached is not None:
        return cached

    rows = run_select(
        "SELECT TO_CHAR(MIN(RIDERSHIP_DATE), 'YYYY-MM-DD') AS MIN_DATE, "
        "TO_CHAR(MAX(RIDERSHIP_DATE), 'YYYY-MM-DD') AS MAX_DATE "
        f"FROM {normalized_table}"
    )
    payload = {
        "min_date": rows[0].get("MIN_DATE") if rows else None,
        "max_date": rows[0].get("MAX_DATE") if rows else None,
    }
    _cache_set(_TABLE_DATE_RANGE_CACHE, _TABLE_DATE_RANGE_CACHE_LOCK, normalized_table, payload, ttl_seconds)
    return payload


def has_table_rows_cached(table_name: str, ttl_seconds: int = 120) -> bool:
    normalized_table = _normalize_table_name(table_name)
    cached = _cache_get(_TABLE_ROWS_CACHE, _TABLE_ROWS_CACHE_LOCK, normalized_table)
    if cached is not None:
        return bool(cached)

    try:
        # Existence checks should stop on the first row instead of scanning the full table.
        rows = run_select(
            f"SELECT 1 AS HAS_ROWS FROM {normalized_table} FETCH FIRST 1 ROWS ONLY"
        )
        payload = bool(rows)
    except Exception:
        payload = False

    _cache_set(_TABLE_ROWS_CACHE, _TABLE_ROWS_CACHE_LOCK, normalized_table, payload, ttl_seconds)
    return payload


def has_rapidrail_od_data_cached(ttl_seconds: int = 120) -> bool:
    return has_table_rows_cached("RIDERSHIP_RAPIDRAIL_OD", ttl_seconds=ttl_seconds)


def get_rapidrail_od_date_range_cached(ttl_seconds: int = 300) -> dict[str, Optional[str]]:
    return get_table_date_range_cached("RIDERSHIP_RAPIDRAIL_OD", ttl_seconds=ttl_seconds)


def get_rapidrail_station_names_cached(ttl_seconds: int = 3600) -> list[str]:
    cached = _cache_get(_STATION_NAMES_CACHE, _STATION_NAMES_CACHE_LOCK, "station_names")
    if cached is not None:
        return list(cached)

    try:
        rows = run_select(
            "SELECT STATION_NAME FROM ("
            "SELECT DISTINCT ORIGIN_STATION AS STATION_NAME "
            "FROM RIDERSHIP_RAPIDRAIL_OD "
            "WHERE UPPER(ORIGIN_STATION) NOT LIKE '%ALL STATIONS%' "
            "UNION "
            "SELECT DISTINCT DESTINATION_STATION AS STATION_NAME "
            "FROM RIDERSHIP_RAPIDRAIL_OD "
            "WHERE UPPER(DESTINATION_STATION) NOT LIKE '%ALL STATIONS%'"
            ") ORDER BY STATION_NAME"
        )
        payload = [str(row.get("STATION_NAME", "")).strip() for row in rows if str(row.get("STATION_NAME", "")).strip()]
    except Exception:
        payload = []

    _cache_set(_STATION_NAMES_CACHE, _STATION_NAMES_CACHE_LOCK, "station_names", payload, ttl_seconds)
    return list(payload)


def get_reasoning_context(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 25,
) -> dict[str, Any]:
    if not (start_date and end_date):
        return {
            "holidays": [],
            "weather": [],
            "service_events": [],
            "date_range": {"start_date": start_date, "end_date": end_date},
        }

    cache_key = (start_date, end_date, int(limit))
    cached = _cache_get(_REASONING_CONTEXT_CACHE, _REASONING_CONTEXT_CACHE_LOCK, cache_key)
    if cached is not None:
        return cached

    result_sets = _run_queries(
        [
            (
                "SELECT TO_CHAR(RIDERSHIP_DATE, 'YYYY-MM-DD') AS RIDERSHIP_DATE, HOLIDAY_NAME "
                "FROM RIDERSHIP_CALENDAR_CONTEXT "
                "WHERE RIDERSHIP_DATE BETWEEN TO_DATE(:start_date, 'YYYY-MM-DD') AND TO_DATE(:end_date, 'YYYY-MM-DD') "
                "AND IS_PUBLIC_HOLIDAY = 'Y' "
                f"ORDER BY RIDERSHIP_DATE FETCH FIRST {int(limit)} ROWS ONLY",
                {"start_date": start_date, "end_date": end_date},
                False,
            ),
            (
                "SELECT TO_CHAR(RIDERSHIP_DATE, 'YYYY-MM-DD') AS RIDERSHIP_DATE, WEATHER_LABEL, RAINFALL_MM, TEMP_C, WARNING_LEVEL "
                "FROM RIDERSHIP_WEATHER_CONTEXT "
                "WHERE RIDERSHIP_DATE BETWEEN TO_DATE(:start_date, 'YYYY-MM-DD') AND TO_DATE(:end_date, 'YYYY-MM-DD') "
                "AND (NVL(WEATHER_LABEL,'UNKNOWN') <> 'UNKNOWN' OR NVL(WARNING_LEVEL,'NONE') <> 'NONE') "
                f"ORDER BY RIDERSHIP_DATE FETCH FIRST {int(limit)} ROWS ONLY",
                {"start_date": start_date, "end_date": end_date},
                False,
            ),
            (
                "SELECT TO_CHAR(EVENT_DATE, 'YYYY-MM-DD') AS EVENT_DATE, MODE_NAME, EVENT_TYPE, SEVERITY, DESCRIPTION "
                "FROM RIDERSHIP_SERVICE_CONTEXT "
                "WHERE EVENT_DATE BETWEEN TO_DATE(:start_date, 'YYYY-MM-DD') AND TO_DATE(:end_date, 'YYYY-MM-DD') "
                f"ORDER BY EVENT_DATE FETCH FIRST {int(limit)} ROWS ONLY",
                {"start_date": start_date, "end_date": end_date},
                False,
            ),
        ]
    )
    if len(result_sets) < 3:
        return {"holidays": [], "weather": [], "service_events": []}

    holidays, weather, service_events = result_sets
    payload = {
        "holidays": holidays,
        "weather": weather,
        "service_events": service_events,
        "date_range": {"start_date": start_date, "end_date": end_date},
    }
    _cache_set(_REASONING_CONTEXT_CACHE, _REASONING_CONTEXT_CACHE_LOCK, cache_key, payload, ttl_seconds=300)
    return payload
