"""
main.py – Orchestrates the full scrape → upload pipeline.
Runs once and exits with code 0 on success.

Usage:
    python main.py [--dry-run] [--limit N]

Environment variables:
    OPENAI_API_KEY        Required for upload step
    OPENAI_ASSISTANT_ID   Optional – attaches vector store to this assistant
"""

import argparse
import logging
import sys
from dotenv import load_dotenv

load_dotenv()

from scraper import scrape
from uploader import upload

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description="OptiBot scraper & uploader pipeline")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scrape articles but skip OpenAI upload",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Limit number of articles to scrape (0 = no limit)",
    )
    args = parser.parse_args()

    # ── Step 1: Scrape ──────────────────────────────────────────────────────────
    logger.info("=" * 60)
    logger.info("STEP 1: Scraping OptiSigns support articles")
    logger.info("=" * 60)
    scrape_counts = scrape(limit=args.limit)

    logger.info(
        "Scrape summary | added=%d updated=%d skipped=%d total=%d",
        scrape_counts["added"],
        scrape_counts["updated"],
        scrape_counts["skipped"],
        scrape_counts["total"],
    )

    if args.dry_run:
        logger.info("--dry-run flag set, skipping OpenAI upload.")
        return 0

    # ── Step 2: Upload ──────────────────────────────────────────────────────────
    logger.info("=" * 60)
    logger.info("STEP 2: Uploading to OpenAI Vector Store")
    logger.info("=" * 60)

    try:
        upload_counts = upload()
    except EnvironmentError as e:
        logger.error("Upload failed: %s", e)
        logger.error("Set OPENAI_API_KEY env var and retry, or use --dry-run to skip upload.")
        return 1

    logger.info(
        "Upload summary | uploaded=%d skipped=%d failed=%d total=%d | vector_store=%s",
        upload_counts["uploaded"],
        upload_counts["skipped"],
        upload_counts["failed"],
        upload_counts["total"],
        upload_counts.get("vector_store_id", "N/A"),
    )

    # ── Summary ─────────────────────────────────────────────────────────────────
    logger.info("=" * 60)
    logger.info("PIPELINE COMPLETE")
    logger.info(
        "  Articles | added=%d updated=%d skipped=%d",
        scrape_counts["added"],
        scrape_counts["updated"],
        scrape_counts["skipped"],
    )
    logger.info(
        "  Upload   | uploaded=%d skipped=%d failed=%d",
        upload_counts["uploaded"],
        upload_counts["skipped"],
        upload_counts["failed"],
    )
    logger.info("  Vector Store: %s", upload_counts.get("vector_store_id", "N/A"))
    logger.info("=" * 60)

    return 0 if upload_counts["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
