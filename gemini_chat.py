"""
gemini_chat.py – OptiBot chat powered by Gemini 2.5 + local Markdown files.

How it works (RAG without a vector DB):
  1. Load all scraped Markdown files from articles/
  2. TF-IDF keyword search to find the top-K most relevant articles
  3. Pack those articles as context into a Gemini 2.5 prompt
  4. Return the answer with Article URL citations

Usage:
    python gemini_chat.py "How do I add a YouTube video?"
    python gemini_chat.py   # interactive REPL mode

Environment:
    GEMINI_API_KEY  — your Google AI Studio API key
"""

import os
import re
import sys
import math
from pathlib import Path
from collections import Counter
from dotenv import load_dotenv

load_dotenv()

from google import genai
from google.genai import types

# ── Config ──────────────────────────────────────────────────────────────────
ARTICLES_DIR = Path("articles")
TOP_K = 5               # articles injected as context per query
MODEL = "gemini-2.5-flash"   # or "gemini-2.5-pro" for deeper reasoning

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

# ── TF-IDF retrieval ─────────────────────────────────────────────────────────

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
            tf_val = count / total
            idf_val = math.log((N + 1) / (df[term] + 1)) + 1
            tfidf[term] = tf_val * idf_val
        doc["tfidf"] = tfidf


def retrieve(question: str, docs: list[dict], k: int = TOP_K) -> list[dict]:
    query_tokens = tokenize(question)
    scored = []
    for doc in docs:
        s = sum(doc.get("tfidf", {}).get(t, 0) for t in query_tokens)
        scored.append((s, doc))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [d for sc, d in scored[:k] if sc > 0]


# ── Article loader ────────────────────────────────────────────────────────────

def load_articles() -> list[dict]:
    docs = []
    for path in sorted(ARTICLES_DIR.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        url_m = re.search(r"\*\*Article URL:\*\*\s*(https?://\S+)", text)
        url = url_m.group(1).rstrip() if url_m else ""
        title_m = re.search(r"^# (.+)$", text, re.MULTILINE)
        title = title_m.group(1) if title_m else path.stem
        docs.append({
            "title": title,
            "url": url,
            "text": text,
            "tokens": tokenize(text),
        })
    return docs


# ── Gemini call ───────────────────────────────────────────────────────────────

def build_context(relevant: list[dict]) -> str:
    parts = []
    for i, doc in enumerate(relevant, 1):
        snippet = doc["text"][:3000]
        parts.append(
            f"--- Document {i}: {doc['title']} ---\n"
            f"Source URL: {doc['url']}\n\n"
            f"{snippet}\n"
        )
    return "\n".join(parts)


def ask(question: str, docs: list[dict], client: genai.Client) -> str:
    relevant = retrieve(question, docs)
    if not relevant:
        return (
            "I couldn't find relevant documentation for that question. "
            "Please contact support@optisigns.com"
        )

    context = build_context(relevant)
    full_prompt = (
        f"{SYSTEM_PROMPT}\n\n"
        f"=== DOCUMENTATION CONTEXT ===\n{context}\n"
        f"=== END CONTEXT ===\n\n"
        f"User question: {question}"
    )

    response = client.models.generate_content(
        model=MODEL,
        contents=full_prompt,
        config=types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(thinking_budget=0),  # fast mode
        ),
    )
    return response.text


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        print("ERROR: Set GEMINI_API_KEY in your .env file")
        sys.exit(1)

    client = genai.Client(api_key=api_key)

    print(f"Loading articles from {ARTICLES_DIR}/ …")
    docs = load_articles()
    build_index(docs)
    print(f"Loaded {len(docs)} articles. Model: {MODEL}\n")

    # CLI single-question mode
    if len(sys.argv) > 1:
        question = " ".join(sys.argv[1:])
        print(f"Q: {question}\n")
        print("=" * 60)
        print(ask(question, docs, client))
        return

    # Interactive REPL
    print("OptiBot (Gemini 2.5) — type 'quit' to exit\n")
    while True:
        try:
            question = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not question or question.lower() in ("quit", "exit", "q"):
            break
        print(f"\nOptiBot: {ask(question, docs, client)}\n")


if __name__ == "__main__":
    main()
