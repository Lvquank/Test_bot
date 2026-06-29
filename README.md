# kb-ingest — OptiBot Support Knowledge Pipeline

A daily scraper + OpenAI Vector Store uploader that powers **OptiBot**, a customer-support chatbot for [OptiSigns.com](https://optisigns.com).

---

## What it does

| Step | Script | Description |
|------|--------|-------------|
| 1 | `scraper.py` | Pulls all articles from `support.optisigns.com` via the Zendesk Help Center API, converts HTML → clean Markdown, saves as `articles/<slug>.md` |
| 2 | `uploader.py` | Uploads changed Markdown files to an OpenAI Vector Store in 50-file batches; attaches the store to the OptiBot Assistant |
| 3 | `main.py` | Orchestrates steps 1 & 2, logs counts, exits `0` on success |

---

## Chunking Strategy

Files are uploaded as `text/plain` Markdown. The vector store uses **static chunking**:

- **`max_chunk_size_tokens: 800`** — most support articles fit in 1–2 chunks; 800 tokens ≈ 600 words, enough for a complete how-to section
- **`chunk_overlap_tokens: 200`** — 25% overlap preserves context across chunk boundaries (e.g. a numbered step that spans two chunks stays coherent)
- Files are batch-attached via `file_batches.create_and_poll()` (50 files per batch) for efficiency and rate-limit safety

**First run result:** 402 articles scraped → 402 files uploaded, 0 failed

---

## Setup

### 1. Clone & install

```bash
git clone https://github.com/YOUR_USERNAME/kb-ingest.git
cd kb-ingest
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.sample .env
# Edit .env and fill in your keys
```

`.env` variables:

| Variable | Required | Description |
|----------|----------|-------------|
| `OPENAI_API_KEY` | ✅ | Your OpenAI API key |
| `OPENAI_ASSISTANT_ID` | Optional | Assistant ID (auto-attach vector store) |

### 3. Create the Assistant (once)

```bash
python create_assistant.py
# Prints: OPENAI_ASSISTANT_ID=asst_xxx
# Paste that ID into .env
```

---

## Running locally

```bash
# Full pipeline (scrape + upload)
python main.py

# Scrape only (no upload)
python main.py --dry-run

# Scrape first 50 articles only (testing)
python main.py --limit 50
```

Logs show: `added=N updated=N skipped=N` for scrape, `uploaded=N skipped=N failed=N` for upload.

---

## Running with Docker

```bash
# Build
docker build -t kb-ingest .

# Run (exits 0 on success)
docker run --rm \
  -e OPENAI_API_KEY=sk-proj-... \
  -e OPENAI_ASSISTANT_ID=asst_... \
  kb-ingest
```

---

## Daily job on DigitalOcean

The pipeline is deployed as a **DigitalOcean App Platform Job** scheduled daily at `02:00 UTC`.

- **Job logs / last run:** https://cloud.digitalocean.com/apps  *(see App → Jobs → kb-ingest-daily)*
- Detect changes via SHA-256 hash of each article's Markdown content
- Only delta (new + updated) articles are uploaded; unchanged articles are skipped
- Log line format: `added=N updated=N skipped=N | uploaded=N skipped=N failed=N`

### `.do/app.yaml` spec (DigitalOcean App Platform)

```yaml
name: kb-ingest
jobs:
  - name: kb-ingest-daily
    kind: PRE_DEPLOY
    run_command: python main.py
    image:
      registry_type: DOCR
      repository: kb-ingest
      tag: latest
    envs:
      - key: OPENAI_API_KEY
        scope: RUN_TIME
        type: SECRET
      - key: OPENAI_ASSISTANT_ID
        scope: RUN_TIME
        type: SECRET
    instance_size_slug: basic-xxs
    instance_count: 1
```

---

## Screenshot

The assistant correctly answers "How do I add a YouTube video?" with cited article URLs:

*(See `screenshot_playground.png` in repo root)*

---

## Project structure

```
kb-ingest/
├── scraper.py           # Zendesk → Markdown scraper
├── uploader.py          # OpenAI Vector Store uploader
├── main.py              # Pipeline orchestrator
├── create_assistant.py  # One-time assistant creation
├── Dockerfile           # Container definition
├── requirements.txt     # Python dependencies
├── .env.sample          # Environment variable template
├── .gitignore           # Excludes .env, articles/, state files
└── README.md
```

---

## Key IDs (this deployment)

| Resource | ID |
|----------|----|
| Vector Store | `vs_6a42ac3e7670819182d9df485430c275` |
| Assistant | `asst_isJUtbBR9Tf0mNYYAldaTXaC` |

---

*OptiSigns is the leader in digital signage software. Questions? support@optisigns.com*
