import logging
from datetime import date, datetime
from typing import Any, Optional

import pandas as pd

from backend.config import settings
from backend.etl.oracle_loader import (
    clear_rapidrail_od_table,
    get_rapidrail_od_date_bounds,
    has_rapidrail_od_rows_in_range,
    insert_rapidrail_od_batch,
    upsert_rapidrail_od_batch,
)

logger = logging.getLogger(__name__)
_DATA = settings.data

EXPECTED_COLUMNS = {"origin", "destination", "date", "ridership"}


def _build_url(year: int) -> str:
    return _DATA.rapidrail_od_url_template.format(year=int(year))


def _normalize_chunk(
    df: pd.DataFrame,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["RIDERSHIP_DATE", "ORIGIN_STATION", "DESTINATION_STATION", "RIDERSHIP"])

    missing = EXPECTED_COLUMNS.difference({str(col).strip().lower() for col in df.columns})
    if missing:
        raise ValueError(f"Rapid Rail OD source is missing columns: {sorted(missing)}")

    renamed = df.rename(
        columns={
            "date": "RIDERSHIP_DATE",
            "origin": "ORIGIN_STATION",
            "destination": "DESTINATION_STATION",
            "ridership": "RIDERSHIP",
        }
    ).copy()

    renamed["RIDERSHIP_DATE"] = pd.to_datetime(renamed["RIDERSHIP_DATE"], errors="coerce")
    renamed["ORIGIN_STATION"] = renamed["ORIGIN_STATION"].astype(str).str.strip()
    renamed["DESTINATION_STATION"] = renamed["DESTINATION_STATION"].astype(str).str.strip()
    renamed["RIDERSHIP"] = pd.to_numeric(renamed["RIDERSHIP"], errors="coerce")

    cleaned = renamed.dropna(
        subset=["RIDERSHIP_DATE", "ORIGIN_STATION", "DESTINATION_STATION", "RIDERSHIP"]
    ).copy()

    if start_date:
        cleaned = cleaned[cleaned["RIDERSHIP_DATE"] >= pd.Timestamp(start_date)]
    if end_date:
        cleaned = cleaned[cleaned["RIDERSHIP_DATE"] <= pd.Timestamp(end_date)]

    cleaned["RIDERSHIP_DATE"] = cleaned["RIDERSHIP_DATE"].dt.strftime("%Y-%m-%d")
    cleaned["RIDERSHIP"] = cleaned["RIDERSHIP"].astype(float)
    return cleaned[["RIDERSHIP_DATE", "ORIGIN_STATION", "DESTINATION_STATION", "RIDERSHIP"]]


def _prepare_rows(df: pd.DataFrame) -> list[dict[str, Any]]:
    # Keep OD ingest memory flatter by iterating over tuples instead of
    # materializing a full records list first.
    return [
        {
            "ridership_date": ridership_date,
            "origin_station": origin_station,
            "destination_station": destination_station,
            "ridership": ridership,
        }
        for ridership_date, origin_station, destination_station, ridership in df[
            ["RIDERSHIP_DATE", "ORIGIN_STATION", "DESTINATION_STATION", "RIDERSHIP"]
        ].itertuples(index=False, name=None)
    ]


def _chunk_rows(
    rows: list[dict[str, Any]], size: int = _DATA.rapidrail_od_batch_size
):
    for idx in range(0, len(rows), size):
        yield rows[idx : idx + size]


def _resolve_requested_date_bounds(
    from_year: int,
    to_year: int,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> tuple[date, date]:
    effective_start = pd.Timestamp(start_date).date() if start_date else date(int(from_year), 1, 1)
    effective_end = pd.Timestamp(end_date).date() if end_date else date(int(to_year), 12, 31)
    return effective_start, effective_end


def _should_use_insert_only(
    from_year: int,
    to_year: int,
    replace_existing: bool = False,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> bool:
    if replace_existing:
        return True

    current_min, current_max = get_rapidrail_od_date_bounds()
    if current_min is None or current_max is None:
        return True

    requested_start, requested_end = _resolve_requested_date_bounds(
        from_year=from_year,
        to_year=to_year,
        start_date=start_date,
        end_date=end_date,
    )

    current_min_date = current_min.date() if isinstance(current_min, datetime) else current_min
    current_max_date = current_max.date() if isinstance(current_max, datetime) else current_max
    if requested_end < current_min_date or requested_start > current_max_date:
        return True

    return not has_rapidrail_od_rows_in_range(requested_start, requested_end)


def run_rapidrail_od_ingest(
    from_year: int,
    to_year: Optional[int] = None,
    replace_existing: bool = False,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> dict[str, int]:
    end_year = int(to_year if to_year is not None else from_year)
    if end_year < int(from_year):
        raise ValueError("to_year must be greater than or equal to from_year")

    if replace_existing:
        clear_rapidrail_od_table()

    insert_only = _should_use_insert_only(
        from_year=int(from_year),
        to_year=end_year,
        replace_existing=replace_existing,
        start_date=start_date,
        end_date=end_date,
    )
    logger.info(
        "Rapid Rail OD load strategy: %s",
        "insert-only append" if insert_only else "merge/upsert",
    )

    total_rows = 0
    success_batches = 0
    failed_batches = 0

    for year in range(int(from_year), end_year + 1):
        source_url = _build_url(year)
        logger.info("Loading Rapid Rail OD data from %s", source_url)

        chunks = pd.read_csv(source_url, chunksize=_DATA.rapidrail_od_chunk_size)
        for chunk_idx, chunk in enumerate(chunks, start=1):
            normalized = _normalize_chunk(chunk, start_date=start_date, end_date=end_date)
            rows = _prepare_rows(normalized)
            total_rows += len(rows)
            if not rows:
                continue

            row_batches = [rows] if insert_only else _chunk_rows(rows)
            for batch in row_batches:
                try:
                    if insert_only:
                        insert_rapidrail_od_batch(batch)
                    else:
                        upsert_rapidrail_od_batch(batch)
                    success_batches += 1
                except Exception:
                    failed_batches += 1
                    logger.exception(
                        "Rapid Rail OD batch failed for year=%s chunk=%s rows=%s",
                        year,
                        chunk_idx,
                        len(batch),
                    )

    return {
        "total_rows": total_rows,
        "success_batches": success_batches,
        "failed_batches": failed_batches,
    }
