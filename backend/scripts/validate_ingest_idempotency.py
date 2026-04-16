import logging
import sys
from dataclasses import dataclass

from backend.config import configure_logging
from backend.etl.etl import run_ingest
from backend.services.sql_service import run_select


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RidershipMetrics:
    row_count: int
    total_ridership: float
    min_date: str | None
    max_date: str | None


def _get_metrics() -> RidershipMetrics:
    sql = """
    SELECT
        COUNT(*) AS ROW_COUNT,
        NVL(SUM(RIDERSHIP), 0) AS TOTAL_RIDERSHIP,
        TO_CHAR(MIN(RIDERSHIP_DATE), 'YYYY-MM-DD') AS MIN_DATE,
        TO_CHAR(MAX(RIDERSHIP_DATE), 'YYYY-MM-DD') AS MAX_DATE
    FROM RIDERSHIP
    """
    rows = run_select(sql)
    row = rows[0] if rows else {}
    row_count = row.get("ROW_COUNT", 0)
    total_ridership = row.get("TOTAL_RIDERSHIP", 0)
    min_date = row.get("MIN_DATE")
    max_date = row.get("MAX_DATE")
    return RidershipMetrics(
        row_count=int(row_count or 0),
        total_ridership=float(total_ridership or 0),
        min_date=min_date,
        max_date=max_date,
    )


def _validate_run(run_name: str, result: dict[str, int]) -> None:
    if result.get("failed_batches", 0) > 0:
        raise RuntimeError(f"{run_name} had failed batches: {result}")
    logger.info("%s summary: %s", run_name, result)


def main() -> int:
    configure_logging(force=True)

    before = _get_metrics()
    logger.info("Before ingest metrics: %s", before)

    first_result = run_ingest()
    _validate_run("First ingest", first_result)
    after_first = _get_metrics()
    logger.info("After first ingest metrics: %s", after_first)

    second_result = run_ingest()
    _validate_run("Second ingest", second_result)
    after_second = _get_metrics()
    logger.info("After second ingest metrics: %s", after_second)

    if after_first != after_second:
        logger.error("Idempotency check failed. Metrics changed on second run.")
        logger.error("After first:  %s", after_first)
        logger.error("After second: %s", after_second)
        return 1

    logger.info("Idempotency check passed. Second ingest did not change table metrics.")
    logger.info("Baseline before first ingest was: %s", before)
    return 0


if __name__ == "__main__":
    sys.exit(main())
