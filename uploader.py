"""
uploader.py – Upload Markdown articles to OpenAI Vector Store and attach to Assistant.

Chunking strategy:
  Uses OpenAI's built-in file-chunking with:
    - chunk_size: 800 tokens  (≈600 words; fits most support articles as single chunks)
    - chunk_overlap: 200 tokens (25% overlap to preserve context across boundaries)
  Files are uploaded as text/markdown. The vector store automatically embeds them.
  We upload only new or changed files (detected by hash from article_state.json).

Counts logged:
  - Files uploaded
  - Files already in store (skipped)
  - Vector store ID and assistant ID used

OpenAI SDK version compatibility: openai>=2.0.0
  In SDK v2, vector stores moved out of beta: client.vector_stores (not client.beta.vector_stores)
  Assistants are still under client.beta.assistants
"""

import os
import json
import logging
import time
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

from openai import OpenAI

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

ARTICLES_DIR = Path("articles")
STATE_FILE = Path("article_state.json")
UPLOAD_STATE_FILE = Path("upload_state.json")

# Chunking config (passed to OpenAI vector store)
CHUNK_SIZE_TOKENS = 800
CHUNK_OVERLAP_TOKENS = 200
BATCH_SIZE = 50  # upload files in batches for efficiency


def load_upload_state() -> dict:
    if UPLOAD_STATE_FILE.exists():
        with open(UPLOAD_STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"vector_store_id": None, "uploaded_files": {}}


def save_upload_state(state: dict) -> None:
    with open(UPLOAD_STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def get_or_create_vector_store(client: OpenAI, upload_state: dict) -> str:
    """Return existing vector store ID or create a new one."""
    vs_id = upload_state.get("vector_store_id")
    if vs_id:
        try:
            vs = client.vector_stores.retrieve(vs_id)
            logger.info("Using existing vector store: %s (%s)", vs.name, vs_id)
            return vs_id
        except Exception:
            logger.warning("Stored vector store ID invalid, creating new one.")

    vs = client.vector_stores.create(
        name="optibot-support-docs",
        chunking_strategy={
            "type": "static",
            "static": {
                "max_chunk_size_tokens": CHUNK_SIZE_TOKENS,
                "chunk_overlap_tokens": CHUNK_OVERLAP_TOKENS,
            },
        },
        expires_after={"anchor": "last_active_at", "days": 365},
    )
    logger.info("Created vector store: %s (%s)", vs.name, vs.id)
    upload_state["vector_store_id"] = vs.id
    save_upload_state(upload_state)
    return vs.id


def list_existing_file_names_in_store(client: OpenAI, vs_id: str) -> dict[str, str]:
    """Return dict of {filename: file_id} for files already in the vector store."""
    existing = {}
    params = {"limit": 100}
    while True:
        page = client.vector_stores.files.list(vector_store_id=vs_id, **params)
        items = page.data
        if not items:
            break
        for vsf in items:
            try:
                file_obj = client.files.retrieve(vsf.id)
                existing[file_obj.filename] = vsf.id
            except Exception:
                pass
        if page.has_more:
            params["after"] = items[-1].id
        else:
            break
    return existing


def upload_batch(client: OpenAI, vs_id: str, file_paths: list[Path]) -> tuple[int, int]:
    """
    Upload a batch of files to the vector store.
    Returns (uploaded_count, failed_count).
    """
    file_ids = []
    uploaded = 0
    failed = 0

    # Step 1: upload files to OpenAI file storage
    for filepath in file_paths:
        try:
            with open(filepath, "rb") as f:
                file_obj = client.files.create(
                    file=(filepath.name, f, "text/plain"),
                    purpose="assistants",
                )
            file_ids.append(file_obj.id)
            logger.info("  UPLOADED : %s → %s", filepath.name, file_obj.id)
        except Exception as e:
            logger.error("  FAILED   : %s – %s", filepath.name, e)
            failed += 1

    if not file_ids:
        return uploaded, failed

    # Step 2: batch-attach to vector store and poll for completion
    try:
        batch = client.vector_stores.file_batches.create_and_poll(
            vector_store_id=vs_id,
            file_ids=file_ids,
        )
        logger.info(
            "  Batch complete | status=%s counts=%s",
            batch.status,
            batch.file_counts,
        )
        uploaded = len(file_ids)
    except Exception as e:
        logger.error("Batch attach failed: %s – trying individual attach", e)
        # Fallback: attach individually
        for fid in file_ids:
            try:
                client.vector_stores.files.create(vector_store_id=vs_id, file_id=fid)
                uploaded += 1
            except Exception as e2:
                logger.error("  Individual attach failed %s: %s", fid, e2)
                failed += 1

    return uploaded, failed


def attach_vector_store_to_assistant(client: OpenAI, assistant_id: str, vs_id: str) -> None:
    """Ensure the vector store is attached to the assistant's file_search tool."""
    try:
        assistant = client.beta.assistants.retrieve(assistant_id)
        tool_resources = assistant.tool_resources

        current_vs_ids = []
        if tool_resources and hasattr(tool_resources, "file_search") and tool_resources.file_search:
            current_vs_ids = tool_resources.file_search.vector_store_ids or []

        if vs_id in current_vs_ids:
            logger.info("Vector store already attached to assistant.")
            return

        client.beta.assistants.update(
            assistant_id,
            tool_resources={"file_search": {"vector_store_ids": [vs_id]}},
        )
        logger.info("Attached vector store %s to assistant %s", vs_id, assistant_id)
    except Exception as e:
        logger.error("Failed to attach vector store to assistant: %s", e)


def upload(article_state: dict | None = None) -> dict:
    """
    Main upload entry point.

    Returns counts: {uploaded, skipped, failed, total, vector_store_id}
    """
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise EnvironmentError("OPENAI_API_KEY environment variable is not set.")

    assistant_id = os.environ.get("OPENAI_ASSISTANT_ID")

    client = OpenAI(api_key=api_key)
    upload_state = load_upload_state()

    vs_id = get_or_create_vector_store(client, upload_state)

    # Get already-uploaded filenames from vector store
    logger.info("Listing existing files in vector store …")
    existing_files = list_existing_file_names_in_store(client, vs_id)
    logger.info("Found %d files already in vector store.", len(existing_files))

    # Load article state to know which files changed
    if article_state is None:
        if STATE_FILE.exists():
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                article_state = json.load(f)
        else:
            article_state = {}

    # Build a lookup: filename → article hash
    filename_to_hash: dict[str, str] = {}
    for art_data in article_state.values():
        fp = art_data.get("filepath", "")
        fname = Path(fp).name if fp else ""
        if fname:
            filename_to_hash[fname] = art_data.get("hash", "")

    md_files = sorted(ARTICLES_DIR.glob("*.md"))
    counts = {"uploaded": 0, "skipped": 0, "failed": 0, "total": len(md_files)}

    uploaded_files = upload_state.get("uploaded_files", {})

    # Determine which files need uploading
    to_upload: list[Path] = []
    for filepath in md_files:
        filename = filepath.name
        current_hash = filename_to_hash.get(filename)
        last_hash = uploaded_files.get(filename, {}).get("hash")
        file_in_store = filename in existing_files

        if file_in_store and current_hash and current_hash == last_hash:
            counts["skipped"] += 1
            continue

        to_upload.append(filepath)

    logger.info(
        "Upload plan: %d to upload, %d skipped (unchanged)",
        len(to_upload),
        counts["skipped"],
    )

    # Upload in batches
    for i in range(0, len(to_upload), BATCH_SIZE):
        batch_files = to_upload[i : i + BATCH_SIZE]
        logger.info(
            "Processing batch %d/%d (%d files) …",
            i // BATCH_SIZE + 1,
            (len(to_upload) + BATCH_SIZE - 1) // BATCH_SIZE,
            len(batch_files),
        )
        batch_uploaded, batch_failed = upload_batch(client, vs_id, batch_files)
        counts["uploaded"] += batch_uploaded
        counts["failed"] += batch_failed

        # Update state for successfully uploaded files
        for filepath in batch_files:
            fname = filepath.name
            h = filename_to_hash.get(fname)
            if h:
                uploaded_files[fname] = {"hash": h}

        time.sleep(1)  # brief pause between batches

    upload_state["uploaded_files"] = uploaded_files
    upload_state["vector_store_id"] = vs_id
    save_upload_state(upload_state)

    # Attach vector store to assistant if assistant ID is set
    if assistant_id:
        attach_vector_store_to_assistant(client, assistant_id, vs_id)
        logger.info("Assistant %s is ready with vector store %s", assistant_id, vs_id)
    else:
        logger.warning(
            "OPENAI_ASSISTANT_ID not set – skipping assistant attachment. "
            "Vector store ID: %s",
            vs_id,
        )

    counts["vector_store_id"] = vs_id
    logger.info(
        "Upload complete | uploaded=%d skipped=%d failed=%d total=%d | vs_id=%s",
        counts["uploaded"],
        counts["skipped"],
        counts["failed"],
        counts["total"],
        vs_id,
    )
    return counts


if __name__ == "__main__":
    upload()
