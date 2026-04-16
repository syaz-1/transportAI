import logging
from typing import Any

import pandas as pd

from backend.config import configure_logging, settings
from backend.etl.api_client import fetch_api_data, source_to_dataframe
from backend.etl.oracle_loader import (
    clear_ridership_table,
    delete_ridership_before_year,
    upsert_batch,
)

logger = logging.getLogger(__name__)
_DATA = settings.data


def _pick_date_column(df: pd.DataFrame) -> str:
    preferred = ["ridership_date", "date", "dt", "month", "day"]
    lower_map = {col.lower(): col for col in df.columns}

    for key in preferred:
        if key in lower_map:
            return lower_map[key]

    for col in df.columns:
        if "date" in col.lower():
            return col

    raise ValueError("No date column found in source data")


def normalize_ridership(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["RIDERSHIP_DATE", "MODE_NAME", "RIDERSHIP"])

    date_col = _pick_date_column(df)
    mode_cols = [col for col in df.columns if col != date_col]

    melted = df.melt(
        id_vars=[date_col],
        value_vars=mode_cols,
        var_name="MODE_NAME",
        value_name="RIDERSHIP",
    ).rename(columns={date_col: "RIDERSHIP_DATE"})

    melted["RIDERSHIP_DATE"] = pd.to_datetime(
        melted["RIDERSHIP_DATE"], errors="coerce"
    ).dt.strftime("%Y-%m-%d")
    melted["MODE_NAME"] = melted["MODE_NAME"].astype(str).str.strip().str.upper()
    melted["RIDERSHIP"] = pd.to_numeric(melted["RIDERSHIP"], errors="coerce")

    cleaned = melted.dropna(subset=["RIDERSHIP_DATE", "MODE_NAME", "RIDERSHIP"]).copy()
    cleaned["RIDERSHIP"] = cleaned["RIDERSHIP"].astype(float)

    logger.info("Normalized rows=%s clean rows=%s", len(melted), len(cleaned))
    return cleaned[["RIDERSHIP_DATE", "MODE_NAME", "RIDERSHIP"]]


def filter_from_year(df: pd.DataFrame, from_year: int) -> pd.DataFrame:
    if df.empty:
        return df
    filtered = df[df["RIDERSHIP_DATE"].astype(str).str[:4].astype(int) >= int(from_year)].copy()
    logger.info("Filtered normalized rows from year %s: %s -> %s", from_year, len(df), len(filtered))
    return filtered


def prepare_rows(df: pd.DataFrame) -> list[dict[str, Any]]:
    # Build loader rows directly from tuples to avoid a large intermediate
    # list from DataFrame.to_dict(orient="records") during bulk ingest.
    return [
        {
            "ridership_date": ridership_date,
            "mode_name": mode_name,
            "ridership": ridership,
        }
        for ridership_date, mode_name, ridership in df[
            ["RIDERSHIP_DATE", "MODE_NAME", "RIDERSHIP"]
        ].itertuples(index=False, name=None)
    ]


def _chunk_rows(rows: list[dict[str, Any]], size: int = _DATA.batch_size):
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


def run_ingest(
    from_year: int = _DATA.from_year, replace_existing: bool = False
) -> dict[str, int]:
    payload = fetch_api_data()
    df = source_to_dataframe(payload)
    normalized_df = normalize_ridership(df)
    normalized_df = filter_from_year(normalized_df, from_year=from_year)
    rows = prepare_rows(normalized_df)

    if not rows:
        logger.warning("No valid rows prepared for Oracle load")
        return {"total_rows": 0, "success_batches": 0, "failed_batches": 0}

    if replace_existing:
        clear_ridership_table()
    else:
        delete_ridership_before_year(from_year)

    success_batches = 0
    failed_batches = 0

    for idx, batch in enumerate(_chunk_rows(rows), start=1):
        try:
            upsert_batch(batch)
            success_batches += 1
            logger.info("Ingest batch %s success (%s rows)", idx, len(batch))
        except Exception:
            failed_batches += 1
            logger.exception("Ingest batch %s failed (%s rows)", idx, len(batch))

    return {
        "total_rows": len(rows),
        "success_batches": success_batches,
        "failed_batches": failed_batches,
    }


if __name__ == "__main__":
    configure_logging()
    result = run_ingest()
    logger.info("ETL finished: %s", result)
