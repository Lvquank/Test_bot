# kb-ingest — OptiBot Support Knowledge Pipeline

> A daily scraper + OpenAI Vector Store uploader + Gemini RAG chat UI that powers **OptiBot**, a customer-support chatbot for [OptiSigns.com](https://optisigns.com).

---

## What it does

| Step | Script | Description |
|------|--------|-------------|
| 1 | `scraper.py` | Pulls all articles from `support.optisigns.com` via the Zendesk Help Center API, converts HTML → clean Markdown, saves as `articles/<slug>.md` |
| 2 | `uploader.py` | Uploads **only new/changed** Markdown files to an OpenAI Vector Store using SHA-256 delta detection; attaches the store to the OptiBot Assistant |
| 3 | `main.py` | Orchestrates steps 1 & 2, logs structured counts, exits `0` on success |
| 4 | `server.py` | FastAPI web server with TF-IDF retrieval + Gemini 2.5 Flash chat UI |
| 5 | `gemini_chat.py` | Standalone CLI chat mode (same RAG logic as server) |

**First run result:** 402 articles scraped → 402 files uploaded, 0 failed.

---

## Architecture

```
Zendesk Help Center API
        │  (Zendesk REST API, paginated 100/page)
        ▼
   scraper.py  ──→  articles/<slug>.md  (HTML → clean Markdown)
        │                    │
        │            SHA-256 hash diff
        ▼                    ▼
   uploader.py  ──→  OpenAI Vector Store  ──→  OpenAI Assistant (file_search)
                                                        │
                                              (optional: OpenAI Playground)
                                                        
   server.py  ──→  TF-IDF retrieval  ──→  Gemini 2.5 Flash  ──→  Web UI
```

---

## Chunking Strategy

Files are uploaded as `text/plain` Markdown. The OpenAI Vector Store uses **static chunking**:

| Parameter | Value | Rationale |
|-----------|-------|-----------|
| `max_chunk_size_tokens` | **800** | Most OptiSigns articles fit in 1–2 chunks; 800 tokens ≈ 600 words = a full how-to section |
| `chunk_overlap_tokens` | **200** | 25% overlap preserves context across chunk boundaries (e.g. a numbered step that spans two chunks stays coherent) |
| Batch size | **50 files/batch** | Stays within API rate limits; uses `file_batches.create_and_poll()` for reliability |

**Chat retrieval (server.py):** TF-IDF keyword search selects the top-5 most relevant articles per query; those articles are packed as context into a Gemini 2.5 Flash prompt.

---

## Project Structure

```
kb-ingest/
├── scraper.py           # Zendesk → Markdown scraper (SHA-256 delta detection)
├── uploader.py          # OpenAI Vector Store uploader (batch upload, delta sync)
├── main.py              # Pipeline orchestrator (scrape → upload, --dry-run, --limit)
├── create_assistant.py  # One-time: create OpenAI Assistant via API
├── gemini_chat.py       # Standalone CLI chat (TF-IDF + Gemini 2.5 Flash)
├── server.py            # FastAPI web server (chat UI + /stats endpoint)
├── ui/
│   └── index.html       # Dark-themed chat frontend (no framework, vanilla JS)
├── .do/
│   └── app.yaml         # DigitalOcean App Platform job spec (daily schedule)
├── Dockerfile           # Container for the scrape+upload pipeline
├── requirements.txt     # Python dependencies
├── .env.sample          # Environment variable template
├── run_ui.bat           # Windows: start the web UI server
├── test.bat             # Windows: run pipeline smoke tests
└── README.md
```

---

## Setup

### 1. Clone & install

```bash
git clone https://github.com/Lvquank/Test_bot.git
cd Test_bot
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.sample .env
# Edit .env and fill in your keys
```

| Variable | Required | Description |
|----------|----------|-------------|
| `OPENAI_API_KEY` | ✅ | Your OpenAI API key (for vector store + assistant) |
| `OPENAI_ASSISTANT_ID` | Optional | Assistant ID — auto-attach vector store. Get from step 3. |
| `GEMINI_API_KEY` | ✅ for UI | Google AI Studio key — powers the web chat interface |

### 3. Create the OpenAI Assistant (once)

```bash
python create_assistant.py
# Prints: OPENAI_ASSISTANT_ID=asst_xxx
# Copy that ID into your .env
```

---

## Running Locally

### Full pipeline (scrape + upload to OpenAI Vector Store)

```bash
python main.py
```

### Scrape only — no upload (safe for testing)

```bash
python main.py --dry-run
```

### Scrape first N articles only

```bash
python main.py --limit 50
```

### Web chat UI

```bash
# Windows
run_ui.bat

# Mac/Linux
uvicorn server:app --host 0.0.0.0 --port 8001
```

Then open **http://localhost:8001** in your browser.

### CLI chat (no server needed)

```bash
python gemini_chat.py "How do I add a YouTube video?"
# or interactive mode:
python gemini_chat.py
```

### Log format

```
added=N updated=N skipped=N | uploaded=N skipped=N failed=N
```

---

## Running with Docker

```bash
# Build
docker build -t kb-ingest .

# Run pipeline once (exits 0 on success)
docker run --rm \
  -e OPENAI_API_KEY=sk-proj-... \
  -e OPENAI_ASSISTANT_ID=asst_... \
  kb-ingest
```

---

## API Endpoints (server.py)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Chat UI (serves `ui/index.html`) |
| `POST` | `/chat` | Send message → get AI reply + source citations |
| `GET` | `/stats` | Health check: article count, model, status |

**Example `/chat` request:**
```bash
curl -X POST http://localhost:8001/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "How do I add a YouTube video?"}'
```

**Response:**
```json
{
  "reply": "To add a YouTube video to OptiSigns...",
  "sources": [
    {"title": "How to use YouTube with OptiSigns", "url": "https://support.optisigns.com/..."}
  ]
}
```

---

## Daily Job on DigitalOcean

The pipeline is deployed as a **DigitalOcean App Platform Scheduled Job** running daily at `02:00 UTC`.

- **Job logs / last run:** https://cloud.digitalocean.com/apps *(App → Jobs → kb-ingest-daily)*
- Detects changes via SHA-256 hash of each article's Markdown content
- Only delta (new + updated) articles are re-uploaded; unchanged articles are skipped
- Exits `0` on success, `1` if any upload fails

### `.do/app.yaml` — DigitalOcean spec

```yaml
name: kb-ingest
region: nyc
jobs:
  - name: kb-ingest-daily
    kind: PRE_DEPLOY
    run_command: python main.py
    dockerfile_path: Dockerfile
    github:
      repo: Lvquank/Test_bot
      branch: main
      deploy_on_push: false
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

## OpenAI Playground Screenshot

The assistant correctly answers *"How do I add a YouTube video?"* with cited article URLs:

*(See `screenshot_playground.png` in repo root — taken from OpenAI Playground after attaching the vector store)*

---

## Key Resource IDs

| Resource | ID |
|----------|----|
| OpenAI Vector Store | `vs_6a42ac3e7670819182d9df485430c275` |
| OpenAI Assistant | `asst_isJUtbBR9Tf0mNYYAldaTXaC` |

---

## Delta Detection — How It Works

```
1. scraper.py fetches article from Zendesk API
2. Converts HTML → Markdown, prepends metadata header
3. Computes SHA-256 hash of full Markdown content
4. Compares with stored hash in article_state.json
   ├── hash unchanged + file exists → SKIPPED (no I/O)
   ├── hash changed → write new .md → mark as UPDATED
   └── new article → write .md → mark as ADDED
5. uploader.py repeats the same logic against upload_state.json
   └── only ADDED/UPDATED files are sent to OpenAI API
```

---

## FAQ

**Q: Why TF-IDF in server.py instead of the OpenAI vector store?**  
A: The web UI uses Gemini (not OpenAI) for inference, so we implement a lightweight local retriever. The OpenAI vector store is used by the OpenAI Playground Assistant independently.

**Q: What if the Gemini API quota is exhausted?**  
A: The free tier allows 20 requests/day. The server now returns a graceful error message instead of crashing with HTTP 500. Upgrade to a paid plan or wait for the daily reset at 00:00 UTC.

**Q: How do I reset and re-scrape all articles?**  
```bash
# Delete state files to force full re-scrape and re-upload
del article_state.json upload_state.json
python main.py
```

---

*OptiSigns is the leader in digital signage software. Questions? support@optisigns.com*
