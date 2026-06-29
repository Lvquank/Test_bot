"""
scraper.py – Pull articles from support.optisigns.com via Zendesk Help Center API.
Converts HTML article body to clean Markdown and saves as <slug>.md.
Detects changes via content-hash so only new/updated articles are re-uploaded.
"""

import os
import re
import json
import hashlib
import logging
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from markdownify import markdownify as md

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

ZENDESK_BASE = "https://support.optisigns.com/api/v2/help_center/en-us"
ARTICLES_DIR = Path("articles")
STATE_FILE = Path("article_state.json")
PER_PAGE = 100  # max allowed by Zendesk


def load_state() -> dict:
    """Load persisted article hashes from disk."""
    if STATE_FILE.exists():
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_state(state: dict) -> None:
    """Persist article hashes to disk."""
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    logger.info("State saved to %s", STATE_FILE)


def slugify(title: str) -> str:
    """Convert an article title to a URL-safe filename slug."""
    slug = title.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_-]+", "-", slug)
    slug = re.sub(r"^-+|-+$", "", slug)
    return slug[:80]  # cap length


def html_to_markdown(html: str, article_url: str) -> str:
    """
    Convert raw Zendesk HTML body to clean Markdown.
    - Strips nav/ads (Zendesk API body is already content-only)
    - Converts headings, code blocks, lists, links
    - Preserves relative links by rebasing them to the support domain
    """
    if not html:
        return ""

    base_domain = "https://support.optisigns.com"

    # Fix relative links before conversion
    html = re.sub(
        r'href="(/[^"]*)"',
        lambda m: f'href="{base_domain}{m.group(1)}"',
        html,
    )

    raw_md = md(
        html,
        heading_style="ATX",
        bullets="-",
        code_language="",
        strip=["script", "style", "nav", "footer", "header", "aside"],
    )

    # Collapse 3+ blank lines to 2
    raw_md = re.sub(r"\n{3,}", "\n\n", raw_md)
    return raw_md.strip()


def fetch_all_articles() -> list[dict]:
    """Paginate through all Zendesk articles and return list of article dicts."""
    articles = []
    url = f"{ZENDESK_BASE}/articles.json"
    params = {"per_page": PER_PAGE, "page": 1}

    while url:
        logger.info("Fetching articles page %s …", params.get("page", "next"))
        resp = requests.get(url, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()

        page_articles = data.get("articles", [])
        articles.extend(page_articles)
        logger.info("  Got %d articles (total so far: %d)", len(page_articles), len(articles))

        # Zendesk pagination: next_page is a full URL or null
        next_url = data.get("next_page")
        if next_url:
            url = next_url
            params = {}  # next_page URL already has page param
        else:
            break

        time.sleep(0.2)  # be polite to the API

    return articles


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def scrape(limit: int = 0) -> dict:
    """
    Main scraping entry point.

    Returns counts: {added, updated, skipped, total}
    limit=0 means no limit (fetch all).
    """
    ARTICLES_DIR.mkdir(exist_ok=True)
    state = load_state()

    articles = fetch_all_articles()
    if limit:
        articles = articles[:limit]

    counts = {"added": 0, "updated": 0, "skipped": 0, "total": len(articles)}
    logger.info("Processing %d articles …", len(articles))

    for article in articles:
        article_id = str(article["id"])
        title = article.get("title", "untitled")
        html_body = article.get("body") or ""
        article_url = article.get("html_url", "")
        updated_at = article.get("updated_at", "")

        # Build clean Markdown
        markdown_body = html_to_markdown(html_body, article_url)

        # Prepend metadata header
        full_md = (
            f"# {title}\n\n"
            f"**Article URL:** {article_url}  \n"
            f"**Last Updated:** {updated_at}\n\n"
            f"---\n\n"
            f"{markdown_body}\n"
        )

        new_hash = content_hash(full_md)
        old_hash = state.get(article_id, {}).get("hash", "")

        slug = slugify(title) or article_id
        filepath = ARTICLES_DIR / f"{slug}.md"

        if new_hash == old_hash and filepath.exists():
            counts["skipped"] += 1
            continue

        # Write file
        filepath.write_text(full_md, encoding="utf-8")

        if article_id in state:
            counts["updated"] += 1
            logger.info("  UPDATED  : %s", filepath.name)
        else:
            counts["added"] += 1
            logger.info("  ADDED    : %s", filepath.name)

        state[article_id] = {
            "hash": new_hash,
            "slug": slug,
            "title": title,
            "url": article_url,
            "updated_at": updated_at,
            "filepath": str(filepath),
        }

    save_state(state)
    logger.info(
        "Scrape complete | added=%d updated=%d skipped=%d total=%d",
        counts["added"],
        counts["updated"],
        counts["skipped"],
        counts["total"],
    )
    return counts


if __name__ == "__main__":
    scrape()
