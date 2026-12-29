"""Entry point:  python main.py   (Extract -> Transform -> Load)

Options:
  --dry-run          extract + transform only, nothing is written to the database
  --cities A B ...   only these cities (names as in config.py)

Exit codes: 0 = success, 1 = failed, 2 = finished but some cities failed.
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

import config
from src.extract import ExtractError, build_session, extract_all
from src.transform import TransformError, transform_all

log = logging.getLogger("pipeline")


def setup_logging() -> None:
    config.LOG_DIR.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    file = RotatingFileHandler(config.LOG_DIR / "pipeline.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    file.setFormatter(fmt)
    logging.basicConfig(level=config.LOG_LEVEL, handlers=[console, file], force=True)


def run(dry_run: bool = False, only: list[str] | None = None) -> int:
    started = datetime.now(timezone.utc)
    cities = [c for c in config.CITIES if not only or c.name.lower() in {n.lower() for n in only}]
    if not cities:
        log.error("No matching cities. Available: %s", ", ".join(c.name for c in config.CITIES))
        return 1
    log.info("Pipeline started: %d city(ies)%s", len(cities), " [dry run]" if dry_run else "")

    try:
        payloads, failed = extract_all(cities, build_session())
        hourly, current = transform_all(payloads, ingested_at=started)
        failed += [n for n in payloads if n not in set(current["city"])]
        if dry_run:
            log.info("Dry run finished. Sample:\n%s", hourly.head().to_string())
        else:
            from src.load import get_engine, load_all  # imported here so --dry-run needs no database library
            load_all(get_engine(), hourly, current, cities)
    except (ExtractError, TransformError) as exc:
        log.error("Pipeline failed: %s", exc)
        return 1
    except Exception:  # unexpected bug or database problem: log the full traceback
        log.exception("Pipeline crashed")
        return 1

    seconds = (datetime.now(timezone.utc) - started).total_seconds()
    if failed:
        log.warning("Finished in %.1fs but these cities failed: %s", seconds, ", ".join(failed))
        return 2
    log.info("Finished successfully in %.1fs", seconds)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Weather ETL pipeline")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--cities", nargs="+")
    args = parser.parse_args()
    setup_logging()
    sys.exit(run(dry_run=args.dry_run, only=args.cities))
