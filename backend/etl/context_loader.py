import argparse
import csv
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Optional

from backend.config import configure_logging

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = ROOT_DIR / "data" / "context"
DEFAULT_SQL_MAPPING_PATH = ROOT_DIR / "sql" / "context_mapping_2019.sql"


@dataclass(frozen=True)
class LoadResult:
    table_name: str
    row_count: int


WEATHER_REQUIRED_COLUMNS = (
    "obs_date",
    "location_code",
    "location_name",
    "weather_label",
    "rainfall_mm",
    "temp_c",
    "warning_level",
    "source_name",
    "source_url",
)

SERVICE_REQUIRED_COLUMNS = (
    "event_date",
    "mode_name",
    "event_type",
    "severity",
    "description",
    "source_name",
    "source_url",
)

WEATHER_MERGE_SQL = """
MERGE INTO WEATHER_STAGING_2019 t
USING (
    SELECT
        TO_DATE(:obs_date, 'YYYY-MM-DD') AS OBS_DATE,
        :location_code AS LOCATION_CODE,
        :location_name AS LOCATION_NAME,
        :weather_label AS WEATHER_LABEL,
        :rainfall_mm AS RAINFALL_MM,
        :temp_c AS TEMP_C,
        :warning_level AS WARNING_LEVEL,
        :source_name AS SOURCE_NAME,
        :source_url AS SOURCE_URL
    FROM dual
) s
ON (
    t.OBS_DATE = s.OBS_DATE
    AND NVL(t.LOCATION_CODE, '-') = NVL(s.LOCATION_CODE, '-')
)
WHEN MATCHED THEN
    UPDATE SET
        t.LOCATION_NAME = s.LOCATION_NAME,
        t.WEATHER_LABEL = s.WEATHER_LABEL,
        t.RAINFALL_MM = s.RAINFALL_MM,
        t.TEMP_C = s.TEMP_C,
        t.WARNING_LEVEL = s.WARNING_LEVEL,
        t.SOURCE_NAME = s.SOURCE_NAME,
        t.SOURCE_URL = s.SOURCE_URL
WHEN NOT MATCHED THEN
    INSERT (
        OBS_DATE,
        LOCATION_CODE,
        LOCATION_NAME,
        WEATHER_LABEL,
        RAINFALL_MM,
        TEMP_C,
        WARNING_LEVEL,
        SOURCE_NAME,
        SOURCE_URL
    )
    VALUES (
        s.OBS_DATE,
        s.LOCATION_CODE,
        s.LOCATION_NAME,
        s.WEATHER_LABEL,
        s.RAINFALL_MM,
        s.TEMP_C,
        s.WARNING_LEVEL,
        s.SOURCE_NAME,
        s.SOURCE_URL
    )
"""

SERVICE_MERGE_SQL = """
MERGE INTO SERVICE_STAGING_2019 t
USING (
    SELECT
        TO_DATE(:event_date, 'YYYY-MM-DD') AS EVENT_DATE,
        :mode_name AS MODE_NAME,
        :event_type AS EVENT_TYPE,
        :severity AS SEVERITY,
        :description AS DESCRIPTION,
        :source_name AS SOURCE_NAME,
        :source_url AS SOURCE_URL
    FROM dual
) s
ON (
    t.EVENT_DATE = s.EVENT_DATE
    AND t.EVENT_TYPE = s.EVENT_TYPE
    AND t.SOURCE_NAME = s.SOURCE_NAME
)
WHEN MATCHED THEN
    UPDATE SET
        t.MODE_NAME = s.MODE_NAME,
        t.SEVERITY = s.SEVERITY,
        t.DESCRIPTION = s.DESCRIPTION,
        t.SOURCE_URL = s.SOURCE_URL
WHEN NOT MATCHED THEN
    INSERT (
        EVENT_DATE,
        MODE_NAME,
        EVENT_TYPE,
        SEVERITY,
        DESCRIPTION,
        SOURCE_NAME,
        SOURCE_URL
    )
    VALUES (
        s.EVENT_DATE,
        s.MODE_NAME,
        s.EVENT_TYPE,
        s.SEVERITY,
        s.DESCRIPTION,
        s.SOURCE_NAME,
        s.SOURCE_URL
    )
"""


def _require_columns(columns: Iterable[str], required: Iterable[str], label: str) -> None:
    available = {str(col).strip().lower() for col in columns}
    missing = [col for col in required if col not in available]
    if missing:
        raise ValueError(f"{label} CSV is missing required columns: {', '.join(missing)}")


def _clean_string(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _normalize_date(value: Any, field_name: str) -> str:
    text = _clean_string(value)
    if not text:
        raise ValueError(f"Invalid {field_name} value: {value!r}")
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name} value: {value!r}") from exc
    if parsed.year != 2019:
        raise ValueError(f"{field_name} must be in 2019, got {value!r}")
    return parsed.strftime("%Y-%m-%d")


def _normalize_number(value: Any) -> Optional[float]:
    text = _clean_string(value)
    if text is None:
        return None
    try:
        numeric = float(text)
    except ValueError as exc:
        raise ValueError(f"Invalid numeric value: {value!r}")
    return numeric


def _load_csv(path: Path, required: Iterable[str], label: str) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"{label} CSV not found: {path}")
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        _require_columns(fieldnames, required, label)
        rows: list[dict[str, Any]] = []
        for row in reader:
            normalized = {str(key).strip().lower(): value for key, value in row.items() if key is not None}
            rows.append(normalized)
    return rows


def _prepare_weather_rows(csv_path: Path) -> list[dict[str, Any]]:
    records = _load_csv(csv_path, WEATHER_REQUIRED_COLUMNS, "Weather")
    rows: list[dict[str, Any]] = []
    for record in records:
        rows.append(
            {
                "obs_date": _normalize_date(record["obs_date"], "obs_date"),
                "location_code": _clean_string(record["location_code"]),
                "location_name": _clean_string(record["location_name"]),
                "weather_label": _clean_string(record["weather_label"]),
                "rainfall_mm": _normalize_number(record["rainfall_mm"]),
                "temp_c": _normalize_number(record["temp_c"]),
                "warning_level": _clean_string(record["warning_level"]),
                "source_name": _clean_string(record["source_name"]),
                "source_url": _clean_string(record["source_url"]),
            }
        )

    if any(not row["source_name"] for row in rows):
        raise ValueError("Weather CSV rows must include source_name")
    return rows


def _prepare_service_rows(csv_path: Path) -> list[dict[str, Any]]:
    records = _load_csv(csv_path, SERVICE_REQUIRED_COLUMNS, "Service")
    rows: list[dict[str, Any]] = []
    for record in records:
        rows.append(
            {
                "event_date": _normalize_date(record["event_date"], "event_date"),
                "mode_name": _clean_string(record["mode_name"]),
                "event_type": _clean_string(record["event_type"]),
                "severity": _clean_string(record["severity"]),
                "description": _clean_string(record["description"]),
                "source_name": _clean_string(record["source_name"]),
                "source_url": _clean_string(record["source_url"]),
            }
        )

    if any(not row["event_type"] for row in rows):
        raise ValueError("Service CSV rows must include event_type")
    if any(not row["source_name"] for row in rows):
        raise ValueError("Service CSV rows must include source_name")
    return rows


def _execute_batch(sql: str, rows: list[dict[str, Any]], table_name: str) -> LoadResult:
    if not rows:
        logger.info("Skipping %s load because the input file has no rows", table_name)
        return LoadResult(table_name=table_name, row_count=0)

    from backend.db.connection import get_connection

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.executemany(sql, rows)
        conn.commit()
        count = cursor.rowcount if cursor.rowcount is not None else len(rows)
        logger.info("%s load committed (%s rows)", table_name, len(rows))
        return LoadResult(table_name=table_name, row_count=int(count))
    except Exception:
        conn.rollback()
        logger.exception("%s load failed", table_name)
        raise
    finally:
        cursor.close()
        conn.close()


def _split_sql_script(script_text: str) -> list[str]:
    statements: list[str] = []
    current: list[str] = []
    for raw_line in script_text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("--"):
            continue
        current.append(raw_line)
        if stripped.endswith(";"):
            statement = "\n".join(current).strip()
            if statement:
                statements.append(statement[:-1].strip())
            current = []

    tail = "\n".join(current).strip()
    if tail:
        statements.append(tail)
    return [statement for statement in statements if statement]


def run_mapping_script(script_path: Path = DEFAULT_SQL_MAPPING_PATH) -> int:
    if not script_path.exists():
        raise FileNotFoundError(f"Mapping SQL not found: {script_path}")

    statements = _split_sql_script(script_path.read_text(encoding="utf-8"))
    if not statements:
        raise ValueError(f"No executable SQL statements found in {script_path}")

    from backend.db.connection import get_connection

    conn = get_connection()
    cursor = conn.cursor()
    try:
        executed = 0
        for statement in statements:
            upper = statement.upper()
            if upper == "COMMIT":
                conn.commit()
                executed += 1
                continue
            cursor.execute(statement)
            executed += 1
        conn.commit()
        logger.info("Mapping script applied (%s statements)", executed)
        return executed
    except Exception:
        conn.rollback()
        logger.exception("Mapping script failed: %s", script_path)
        raise
    finally:
        cursor.close()
        conn.close()


def summarize_context_counts() -> dict[str, int]:
    sql = """
    SELECT 'WEATHER_STAGING_2019' AS TABLE_NAME, COUNT(*) AS ROW_COUNT FROM WEATHER_STAGING_2019
    UNION ALL
    SELECT 'SERVICE_STAGING_2019', COUNT(*) FROM SERVICE_STAGING_2019
    UNION ALL
    SELECT 'RIDERSHIP_WEATHER_CONTEXT', COUNT(*) FROM RIDERSHIP_WEATHER_CONTEXT
    UNION ALL
    SELECT 'RIDERSHIP_SERVICE_CONTEXT', COUNT(*) FROM RIDERSHIP_SERVICE_CONTEXT
    """
    from backend.db.connection import get_connection

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(sql)
        return {str(name): int(count or 0) for name, count in cursor.fetchall()}
    finally:
        cursor.close()
        conn.close()


def load_context_2019(
    weather_csv: Path,
    service_csv: Path,
    run_mapping: bool = True,
) -> dict[str, Any]:
    weather_rows = _prepare_weather_rows(weather_csv)
    service_rows = _prepare_service_rows(service_csv)

    weather_result = _execute_batch(WEATHER_MERGE_SQL, weather_rows, "WEATHER_STAGING_2019")
    service_result = _execute_batch(SERVICE_MERGE_SQL, service_rows, "SERVICE_STAGING_2019")

    mapping_statements = 0
    if run_mapping:
        mapping_statements = run_mapping_script()

    summary = summarize_context_counts()
    return {
        "weather_rows_loaded": weather_result.row_count,
        "service_rows_loaded": service_result.row_count,
        "mapping_statements": mapping_statements,
        "counts": summary,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Load 2019 weather/service context CSVs into Oracle staging and map them into context tables."
    )
    parser.add_argument(
        "--weather-csv",
        type=Path,
        default=DEFAULT_DATA_DIR / "weather_2019_template.csv",
        help="Path to the 2019 weather CSV file.",
    )
    parser.add_argument(
        "--service-csv",
        type=Path,
        default=DEFAULT_DATA_DIR / "service_2019_template.csv",
        help="Path to the 2019 service-event CSV file.",
    )
    parser.add_argument(
        "--skip-mapping",
        action="store_true",
        help="Load staging tables only and skip sql/context_mapping_2019.sql.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    configure_logging(force=True)

    result = load_context_2019(
        weather_csv=args.weather_csv,
        service_csv=args.service_csv,
        run_mapping=not args.skip_mapping,
    )
    logger.info("Context load result: %s", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
