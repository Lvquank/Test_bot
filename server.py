"""
server.py – FastAPI backend for OptiBot UI
Serves the chat UI at http://localhost:8000
"""

import os
import re
import math
from pathlib import Path
from collections import Counter
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from google import genai
from google.genai import types

# ── Config ────────────────────────────────────────────────────────────────────
ARTICLES_DIR = Path("articles")
TOP_K = 5
MODEL = "gemini-2.5-flash"

SYSTEM_PROMPT = (
    "You are OptiBot, the customer-support bot for OptiSigns.com.\n"
    "• Tone: helpful, factual, concise.\n"
    "• Only answer using the provided documentation context.\n"
    "• Max 5 bullet points; if more detail is needed, link to the doc.\n"
    "• Always cite up to 3 \"Article URL:\" lines at the end of your reply.\n"
    "• If the answer is not in the docs, say: "
    "\"I couldn't find that in the OptiSigns documentation. "
    "Please contact support@optisigns.com\"\n"
)

# ── TF-IDF helpers ────────────────────────────────────────────────────────────
def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())

def build_index(docs: list[dict]) -> None:
    N = len(docs)
    df: Counter = Counter()
    for doc in docs:
        for term in set(doc["tokens"]):
            df[term] += 1
    for doc in docs:
        tf = Counter(doc["tokens"])
        total = len(doc["tokens"]) or 1
        tfidf = {}
        for term, count in tf.items():
            tfidf[term] = (count / total) * (math.log((N + 1) / (df[term] + 1)) + 1)
        doc["tfidf"] = tfidf

def retrieve(question: str, docs: list[dict], k: int = TOP_K) -> list[dict]:
    query_tokens = tokenize(question)
    scored = [(sum(d.get("tfidf", {}).get(t, 0) for t in query_tokens), d) for d in docs]
    scored.sort(key=lambda x: x[0], reverse=True)
    return [d for sc, d in scored[:k] if sc > 0]

def load_articles() -> list[dict]:
    docs = []
    for path in sorted(ARTICLES_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        url_m = re.search(r"\*\*Article URL:\*\*\s*(https?://\S+)", text)
        url = url_m.group(1).rstrip() if url_m else ""
        title_m = re.search(r"^# (.+)$", text, re.MULTILINE)
        title = title_m.group(1) if title_m else path.stem
        docs.append({"title": title, "url": url, "text": text, "tokens": tokenize(text)})
    return docs

def build_context(relevant: list[dict]) -> str:
    parts = []
    for i, doc in enumerate(relevant, 1):
        parts.append(
            f"--- Document {i}: {doc['title']} ---\n"
            f"Source URL: {doc['url']}\n\n"
            f"{doc['text'][:3000]}\n"
        )
    return "\n".join(parts)

# ── App startup ───────────────────────────────────────────────────────────────
app = FastAPI(title="OptiBot UI")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Load everything at startup
api_key = os.environ.get("GEMINI_API_KEY", "")
gemini_client = genai.Client(api_key=api_key) if api_key else None

print("Loading articles …")
DOCS = load_articles()
build_index(DOCS)
print(f"Loaded {len(DOCS)} articles. Model: {MODEL}")

# ── Routes ────────────────────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    message: str

@app.post("/chat")
async def chat(req: ChatRequest):
    if not gemini_client:
        return {"reply": "GEMINI_API_KEY not set in .env", "sources": []}

    relevant = retrieve(req.message, DOCS)
    if not relevant:
        return {
            "reply": "I couldn't find that in the OptiSigns documentation. Please contact support@optisigns.com",
            "sources": []
        }

    context = build_context(relevant)
    full_prompt = (
        f"{SYSTEM_PROMPT}\n\n"
        f"=== DOCUMENTATION CONTEXT ===\n{context}\n"
        f"=== END CONTEXT ===\n\n"
        f"User question: {req.message}"
    )

    try:
        response = gemini_client.models.generate_content(
            model=MODEL,
            contents=full_prompt,
            config=types.GenerateContentConfig(
                thinking_config=types.ThinkingConfig(thinking_budget=0),
            ),
        )
        reply_text = response.text
    except Exception as e:
        err = str(e)
        if "429" in err or "RESOURCE_EXHAUSTED" in err or "quota" in err.lower():
            reply_text = (
                "⚠️ The AI model is temporarily rate-limited (free tier). "
                "Please wait a minute and try again, or upgrade the API plan."
            )
        else:
            reply_text = f"⚠️ An error occurred while generating the response. Please try again."

    # Extract source URLs from relevant docs
    sources = [{"title": d["title"], "url": d["url"]} for d in relevant if d["url"]][:3]

    return {"reply": reply_text, "sources": sources}

@app.get("/stats")
async def stats():
    return {
        "articles": len(DOCS),
        "model": MODEL,
        "status": "ready" if gemini_client else "no api key",
    }

@app.get("/", response_class=HTMLResponse)
async def index():
    html = Path("ui/index.html").read_text(encoding="utf-8")
    return HTMLResponse(content=html)
