import logging
import math
from datetime import date
from decimal import Decimal
from typing import Any, Optional

from backend.db.connection import get_connection

logger = logging.getLogger(__name__)

_RIDERSHIP_MERGE_SQL = """
MERGE INTO RIDERSHIP t
USING (
    SELECT
        TO_DATE(:ridership_date, 'YYYY-MM-DD') AS RIDERSHIP_DATE,
        :mode_name AS MODE_NAME,
        :ridership AS RIDERSHIP
    FROM dual
) s
ON (
    t.RIDERSHIP_DATE = s.RIDERSHIP_DATE
    AND t.MODE_NAME = s.MODE_NAME
)
WHEN MATCHED THEN
    UPDATE SET t.RIDERSHIP = s.RIDERSHIP
WHEN NOT MATCHED THEN
    INSERT (RIDERSHIP_DATE, MODE_NAME, RIDERSHIP)
    VALUES (s.RIDERSHIP_DATE, s.MODE_NAME, s.RIDERSHIP)
"""

_RAPIDRAIL_OD_MERGE_SQL = """
MERGE INTO RIDERSHIP_RAPIDRAIL_OD t
USING (
    SELECT
        TO_DATE(:ridership_date, 'YYYY-MM-DD') AS RIDERSHIP_DATE,
        :origin_station AS ORIGIN_STATION,
        :destination_station AS DESTINATION_STATION,
        :ridership AS RIDERSHIP
    FROM dual
) s
ON (
    t.RIDERSHIP_DATE = s.RIDERSHIP_DATE
    AND t.ORIGIN_STATION = s.ORIGIN_STATION
    AND t.DESTINATION_STATION = s.DESTINATION_STATION
)
WHEN MATCHED THEN
    UPDATE SET t.RIDERSHIP = s.RIDERSHIP
WHEN NOT MATCHED THEN
    INSERT (RIDERSHIP_DATE, ORIGIN_STATION, DESTINATION_STATION, RIDERSHIP)
    VALUES (s.RIDERSHIP_DATE, s.ORIGIN_STATION, s.DESTINATION_STATION, s.RIDERSHIP)
"""

_RAPIDRAIL_OD_INSERT_SQL = """
INSERT INTO RIDERSHIP_RAPIDRAIL_OD (
    RIDERSHIP_DATE,
    ORIGIN_STATION,
    DESTINATION_STATION,
    RIDERSHIP
) VALUES (
    TO_DATE(:ridership_date, 'YYYY-MM-DD'),
    :origin_station,
    :destination_station,
    :ridership
)
"""


def _clean_value(value: Any) -> Any:
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, Decimal):
        return float(value)
    return value


def _clean_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{key: _clean_value(value) for key, value in row.items()} for row in rows]


def _executemany(sql: str, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.executemany(sql, _clean_rows(rows))
        conn.commit()
        return len(rows)
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def clear_ridership_table() -> int:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("TRUNCATE TABLE RIDERSHIP")
        logger.info("RIDERSHIP table truncated via python-oracledb")
        return 0
    finally:
        cursor.close()
        conn.close()


def delete_ridership_before_year(from_year: int) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "DELETE FROM RIDERSHIP WHERE RIDERSHIP_DATE < :cutoff",
            {"cutoff": date(int(from_year), 1, 1)},
        )
        conn.commit()
        logger.info("Deleted RIDERSHIP rows before year %s via python-oracledb", from_year)
        return 0
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def upsert_batch(rows: list[dict[str, Any]]) -> int:
    inserted = _executemany(_RIDERSHIP_MERGE_SQL, rows)
    if inserted:
        logger.info("RIDERSHIP upsert success via python-oracledb: rows=%s", inserted)
    return inserted


def clear_rapidrail_od_table() -> int:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("TRUNCATE TABLE RIDERSHIP_RAPIDRAIL_OD")
        logger.info("RIDERSHIP_RAPIDRAIL_OD table truncated via python-oracledb")
        return 0
    finally:
        cursor.close()
        conn.close()


def get_rapidrail_od_date_bounds() -> tuple[Optional[date], Optional[date]]:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "SELECT MIN(RIDERSHIP_DATE), MAX(RIDERSHIP_DATE) FROM RIDERSHIP_RAPIDRAIL_OD"
        )
        min_date, max_date = cursor.fetchone()
        return min_date, max_date
    finally:
        cursor.close()
        conn.close()


def has_rapidrail_od_rows_in_range(start_date: date, end_date: date) -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT 1
            FROM RIDERSHIP_RAPIDRAIL_OD
            WHERE RIDERSHIP_DATE BETWEEN :start_date AND :end_date
            FETCH FIRST 1 ROWS ONLY
            """,
            {"start_date": start_date, "end_date": end_date},
        )
        return cursor.fetchone() is not None
    finally:
        cursor.close()
        conn.close()


def upsert_rapidrail_od_batch(rows: list[dict[str, Any]]) -> int:
    inserted = _executemany(_RAPIDRAIL_OD_MERGE_SQL, rows)
    if inserted:
        logger.info("Rapid Rail OD upsert success via python-oracledb: rows=%s", inserted)
    return inserted


def insert_rapidrail_od_batch(rows: list[dict[str, Any]]) -> int:
    inserted = _executemany(_RAPIDRAIL_OD_INSERT_SQL, rows)
    if inserted:
        logger.info("Rapid Rail OD insert success via python-oracledb: rows=%s", inserted)
    return inserted
