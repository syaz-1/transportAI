import argparse
import logging
import sys

from backend.config import configure_logging, settings
from backend.etl.etl import run_ingest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Replace RIDERSHIP with official full-dataset rows from a given year onward."
    )
    parser.add_argument(
        "--from-year",
        type=int,
        default=settings.data.from_year,
        help="Load rows from this year onward after clearing the current RIDERSHIP table.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    configure_logging(force=True)

    result = run_ingest(from_year=args.from_year, replace_existing=True)
    logging.getLogger(__name__).info("Reload finished: %s", result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
