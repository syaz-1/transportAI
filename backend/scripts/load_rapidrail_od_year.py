import argparse
import logging

from backend.config import configure_logging
from backend.etl.rapidrail_od_etl import run_rapidrail_od_ingest


def main() -> None:
    parser = argparse.ArgumentParser(description="Load Rapid Rail daily OD data into Oracle.")
    parser.add_argument("--from-year", type=int, required=True)
    parser.add_argument("--to-year", type=int)
    parser.add_argument("--replace-existing", action="store_true")
    parser.add_argument("--start-date", type=str)
    parser.add_argument("--end-date", type=str)
    args = parser.parse_args()

    configure_logging(force=True)

    result = run_rapidrail_od_ingest(
        from_year=args.from_year,
        to_year=args.to_year,
        replace_existing=args.replace_existing,
        start_date=args.start_date,
        end_date=args.end_date,
    )
    logging.getLogger(__name__).info("Rapid Rail OD load finished: %s", result)


if __name__ == "__main__":
    main()
