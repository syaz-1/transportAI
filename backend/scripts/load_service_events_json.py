import argparse
import json
import logging
import sys
from pathlib import Path

from backend.config import configure_logging
from backend.db.connection import get_connection

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_JSON_PATH = ROOT_DIR / "data" / "context" / "rapidkl_official_service_events.json"

_MERGE_SQL = """
MERGE INTO RIDERSHIP_SERVICE_CONTEXT t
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
    AND NVL(t.MODE_NAME, '-') = NVL(s.MODE_NAME, '-')
    AND t.EVENT_TYPE = s.EVENT_TYPE
    AND NVL(t.SOURCE_NAME, '-') = NVL(s.SOURCE_NAME, '-')
)
WHEN MATCHED THEN
    UPDATE SET
        t.SEVERITY = s.SEVERITY,
        t.DESCRIPTION = s.DESCRIPTION,
        t.SOURCE_URL = s.SOURCE_URL
WHEN NOT MATCHED THEN
    INSERT (
        EVENT_DATE, MODE_NAME, EVENT_TYPE, SEVERITY, DESCRIPTION, SOURCE_NAME, SOURCE_URL
    )
    VALUES (
        s.EVENT_DATE, s.MODE_NAME, s.EVENT_TYPE, s.SEVERITY, s.DESCRIPTION, s.SOURCE_NAME, s.SOURCE_URL
    )
"""


def _normalize_records(records: list[dict[str, str]]) -> list[dict[str, str]]:
    normalized: list[dict[str, str]] = []
    for record in records:
        normalized.append(
            {
                "event_date": str(record["event_date"]).strip(),
                "mode_name": str(record.get("mode_name") or "").strip() or None,
                "event_type": str(record["event_type"]).strip(),
                "severity": str(record.get("severity") or "").strip() or None,
                "description": str(record.get("description") or "").strip() or None,
                "source_name": str(record.get("source_name") or "").strip() or None,
                "source_url": str(record.get("source_url") or "").strip() or None,
            }
        )
    return normalized


def load_records(records: list[dict[str, str]]) -> None:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.executemany(_MERGE_SQL, _normalize_records(records))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Load curated official Rapid KL service events into RIDERSHIP_SERVICE_CONTEXT.")
    parser.add_argument("--json-path", type=Path, default=DEFAULT_JSON_PATH)
    args = parser.parse_args()

    configure_logging(force=True)
    logger = logging.getLogger(__name__)

    records = json.loads(args.json_path.read_text(encoding="utf-8"))
    if not isinstance(records, list) or not records:
        raise RuntimeError("JSON file did not contain any records")

    load_records(records)
    logger.info("Loaded %s official service events from %s", len(records), args.json_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
