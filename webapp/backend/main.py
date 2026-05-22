"""
main.py
-------
FastAPI backend for the CyberIR RAG web application.

Endpoints:
  POST /api/query  — streaming SSE inference (RAG, baseline, compare)
  GET  /api/stats  — collection and model statistics
  GET  /api/health — liveness check for Ollama and ChromaDB
"""

import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import AsyncGenerator, List, Dict

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Path setup — make src/ importable
# ---------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parent.parent.parent  # .../RAG design/
SRC_DIR = REPO_ROOT / "src"
DATA_DIR = REPO_ROOT / "data"
CHROMA_DIR = DATA_DIR / "chroma_db"

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

# ---------------------------------------------------------------------------
# Lazy singletons — initialised once on first request to keep startup fast
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

_retriever = None
_embedder = None

COLLECTION_NAME = "cybersecurity_ir"
EMBED_MODEL = "all-MiniLM-L6-v2"
LLM_MODEL = "mistral"

SOURCE_DISPLAY_MAP = {
    "NIST SP 800-61r2": "nist",
    "CISA Advisory": "cisa",
    "Stack Exchange Security": "stackexchange",
    "MITRE ATT&CK": "mitre",
}


def get_retriever():
    global _retriever
    if _retriever is None:
        import chromadb
        from retriever import ChromaRetriever
        _retriever = ChromaRetriever(str(CHROMA_DIR), COLLECTION_NAME)
    return _retriever


def get_embedder():
    global _embedder
    if _embedder is None:
        from sentence_transformers import SentenceTransformer
        _embedder = SentenceTransformer(EMBED_MODEL)
    return _embedder


# ---------------------------------------------------------------------------
# Prompt templates (mirroring generator.py for self-contained streaming)
# ---------------------------------------------------------------------------

RAG_SYSTEM = (
    "You are a cybersecurity expert helping practitioners with incident response."
)

RAG_PROMPT_TEMPLATE = """\
You are a cybersecurity expert helping practitioners with incident response.
Use ONLY the following context to answer the question. If the context does not
contain enough information, say so explicitly.

Context:
{context}

Question: {question}

Provide 3 concise, actionable guidelines:"""

BASELINE_PROMPT_TEMPLATE = """\
You are a cybersecurity expert helping practitioners with incident response.
Answer the following question with 3 concise, actionable guidelines.

Question: {question}

Provide 3 concise, actionable guidelines:"""


def build_rag_prompt(question: str, chunks: List[Dict]) -> str:
    parts = []
    for i, chunk in enumerate(chunks, 1):
        src = chunk.get("source", "Unknown")
        section = chunk.get("section", "")
        header = f"[Source {i}: {src}" + (f" — {section}" if section else "") + "]"
        parts.append(f"{header}\n{chunk['text']}")
    context = "\n\n---\n\n".join(parts)
    return RAG_PROMPT_TEMPLATE.format(context=context, question=question)


def build_baseline_prompt(question: str) -> str:
    return BASELINE_PROMPT_TEMPLATE.format(question=question)


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(title="CyberIR RAG API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    mode: str = Field("rag", pattern="^(rag|baseline|compare)$")
    top_k: int = Field(3, ge=1, le=5)


# ---------------------------------------------------------------------------
# SSE helpers
# ---------------------------------------------------------------------------

def sse(event: str, data: dict) -> str:
    """Format a single SSE frame."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def stream_ollama(prompt: str, event_token: str, event_done: str) -> AsyncGenerator[str, None]:
    """
    Stream tokens from Ollama and yield SSE frames.
    Yields event_token frames for each token and a final event_done frame.
    Returns the full assembled answer via the done payload.
    """
    import ollama

    full_answer = []
    try:
        stream = ollama.chat(
            model=LLM_MODEL,
            messages=[{"role": "user", "content": prompt}],
            stream=True,
            options={"temperature": 0.1, "num_predict": 512},
        )
        for chunk in stream:
            token = chunk["message"]["content"]
            if token:
                full_answer.append(token)
                yield sse(event_token, {"token": token})
                # Yield control so the event loop can flush the response
                await asyncio.sleep(0)
    except Exception as exc:
        err = str(exc)
        yield sse("error", {"message": f"LLM error: {err}"})
        return

    yield sse(event_done, {"answer": "".join(full_answer)})


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.post("/api/query")
async def query_endpoint(req: QueryRequest):
    """
    Streaming SSE endpoint.  Events (in order):
      status  → retrieving context
      chunks  → retrieved chunks (RAG / compare modes)
      rag_token / rag_done   → streamed RAG answer
      baseline_token / baseline_done → streamed baseline answer (compare mode)
      done    → sentinel
    """

    async def generate() -> AsyncGenerator[bytes, None]:
        # 1. Status
        yield sse("status", {"message": "Retrieving context..."}).encode()

        chunks_payload: List[Dict] = []

        if req.mode in ("rag", "compare"):
            try:
                retriever = get_retriever()
                embedder = get_embedder()
                raw_chunks = retriever.retrieve(req.question, top_k=req.top_k, embedder=embedder)
            except Exception as exc:
                yield sse("error", {"message": f"Retrieval error: {exc}"}).encode()
                yield sse("done", {}).encode()
                return

            # Normalise source labels for the frontend
            for c in raw_chunks:
                chunks_payload.append({
                    "text": c["text"],
                    "source": c.get("source", ""),
                    "url": c.get("url", ""),
                    "score": c.get("score", 0.0),
                    "section": c.get("section", ""),
                })

            yield sse("chunks", {"chunks": chunks_payload}).encode()

        # 2. RAG answer
        if req.mode in ("rag", "compare"):
            yield sse("status", {"message": "Generating RAG answer..."}).encode()
            rag_prompt = build_rag_prompt(req.question, chunks_payload)
            async for frame in stream_ollama(rag_prompt, "rag_token", "rag_done"):
                yield frame.encode()

        # 3. Baseline answer
        if req.mode in ("baseline", "compare"):
            yield sse("status", {"message": "Generating baseline answer..."}).encode()
            baseline_prompt = build_baseline_prompt(req.question)
            async for frame in stream_ollama(baseline_prompt, "baseline_token", "baseline_done"):
                yield frame.encode()

        # 4. Done
        yield sse("done", {}).encode()

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.get("/api/stats")
async def stats_endpoint():
    """Return collection and model statistics."""
    try:
        retriever = get_retriever()
        col = retriever.collection
        count = col.count()

        # Count per source
        all_meta = col.get(include=["metadatas"])["metadatas"]
        source_counts: Dict[str, int] = {}
        for m in all_meta:
            src = m.get("source", "unknown")
            # Map to short key
            short = SOURCE_DISPLAY_MAP.get(src, src.lower().replace(" ", "_"))
            source_counts[short] = source_counts.get(short, 0) + 1

        return {
            "total_chunks": count,
            "sources": {
                "nist": source_counts.get("nist", 0),
                "cisa": source_counts.get("cisa", 0),
                "stackexchange": source_counts.get("stackexchange", 0),
                "mitre": source_counts.get("mitre", 0),
            },
            "model": LLM_MODEL,
            "embed_model": EMBED_MODEL,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/health")
async def health_endpoint():
    """Liveness check for Ollama and ChromaDB."""
    ollama_ok = False
    chromadb_ok = False

    # Check Ollama
    try:
        import ollama
        ollama.list()
        ollama_ok = True
    except Exception:
        pass

    # Check ChromaDB
    try:
        retriever = get_retriever()
        retriever.collection.count()
        chromadb_ok = True
    except Exception:
        pass

    return {
        "status": "ok" if (ollama_ok and chromadb_ok) else "degraded",
        "ollama": ollama_ok,
        "chromadb": chromadb_ok,
    }


# ---------------------------------------------------------------------------
# Dev entry-point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
