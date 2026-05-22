"""
app.py
------
Gradio web interface for the Cybersecurity Incident Response RAG system.
Allows practitioners to query the knowledge base and receive AI-generated
guidelines grounded in authoritative sources (NIST, CISA, MITRE ATT&CK).

Run:  python app.py
"""

import sys
import os
from pathlib import Path

# Add src/ to path so we can import project modules
sys.path.insert(0, str(Path(__file__).parent / "src"))

import gradio as gr
import chromadb
from sentence_transformers import SentenceTransformer
import ollama

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
CHROMA_DIR   = str(Path(__file__).parent / "data" / "chroma_db")
COLLECTION   = "cybersecurity_ir"
EMBED_MODEL  = "all-MiniLM-L6-v2"
LLM_MODEL    = "mistral"
TOP_K        = 3

EXAMPLE_QUERIES = [
    "What are the first steps when detecting a ransomware infection?",
    "How should we handle spear-phishing attempts in a mid-sized enterprise?",
    "How do we contain a data breach involving customer PII?",
    "What evidence should we preserve for forensic analysis during an incident?",
    "How do we recover systems safely after a malware infection?",
    "What should be included in an incident response plan for a small organisation?",
    "How do we perform post-incident analysis after a security breach?",
    "What is the recommended process for notifying stakeholders after a cyber incident?",
    "How should we prioritise vulnerabilities during an active incident?",
    "What metrics should we track to measure incident response effectiveness?",
]

RAG_PROMPT = """\
You are a cybersecurity expert helping practitioners with incident response.
Use ONLY the following context to answer the question. If the context does not
contain enough information, say so explicitly rather than guessing.

Context:
{context}

Question: {question}

Provide 3 concise, actionable guidelines based on the context above:"""

BASELINE_PROMPT = """\
You are a cybersecurity expert helping practitioners with incident response.

Question: {question}

Provide 3 concise, actionable guidelines:"""

# ---------------------------------------------------------------------------
# Load models once at startup
# ---------------------------------------------------------------------------
print("Loading embedding model…")
embedder = SentenceTransformer(EMBED_MODEL)

print("Connecting to ChromaDB…")
try:
    chroma_client = chromadb.PersistentClient(path=CHROMA_DIR)
    collection = chroma_client.get_collection(COLLECTION)
    DOC_COUNT = collection.count()
    print(f"ChromaDB ready — {DOC_COUNT} chunks indexed.")
    DB_READY = True
except Exception as e:
    print(f"ChromaDB not ready: {e}")
    print("Run notebook 02 first to build the index.")
    collection = None
    DOC_COUNT = 0
    DB_READY = False

def check_ollama():
    try:
        ollama.chat(model=LLM_MODEL, messages=[{"role": "user", "content": "ping"}])
        return True
    except Exception:
        return False

# ---------------------------------------------------------------------------
# Core functions
# ---------------------------------------------------------------------------

def retrieve(query: str, top_k: int = TOP_K):
    if not DB_READY:
        return []
    query_emb = embedder.encode([query])[0].tolist()
    results = collection.query(
        query_embeddings=[query_emb],
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )
    chunks = []
    for doc, meta, dist in zip(
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0],
    ):
        chunks.append({
            "text": doc,
            "source": meta.get("source", "unknown"),
            "url": meta.get("url", ""),
            "score": round(1 - dist, 3),
        })
    return chunks


def generate(prompt: str) -> str:
    try:
        response = ollama.chat(
            model=LLM_MODEL,
            messages=[{"role": "user", "content": prompt}],
        )
        return response["message"]["content"].strip()
    except Exception as e:
        return f"Error: Ollama not reachable. Make sure `ollama serve` is running.\n\nDetails: {e}"


def format_chunks(chunks: list) -> str:
    if not chunks:
        return "*No chunks retrieved — run notebook 02 to build the index first.*"
    parts = []
    for i, c in enumerate(chunks, 1):
        src = c["source"].replace("_", " ").title()
        score = c["score"]
        url = f" ([link]({c['url']}))" if c["url"] else ""
        parts.append(
            f"**Chunk {i}** — *{src}*{url} &nbsp; `relevance: {score}`\n\n{c['text']}"
        )
    return "\n\n---\n\n".join(parts)


# ---------------------------------------------------------------------------
# Gradio handler
# ---------------------------------------------------------------------------

def run_query(query: str, mode: str, top_k: int):
    if not query.strip():
        return "", "", "", gr.update(visible=False)

    status_msg = ""

    if mode in ("RAG only", "RAG vs Baseline (compare)"):
        chunks = retrieve(query, int(top_k))
        context = "\n\n".join(c["text"] for c in chunks)
        rag_answer = generate(RAG_PROMPT.format(context=context, question=query))
        chunks_md = format_chunks(chunks)
    else:
        chunks = []
        rag_answer = ""
        chunks_md = "*Retrieval skipped in Baseline-only mode.*"

    if mode in ("Baseline only", "RAG vs Baseline (compare)"):
        baseline_answer = generate(BASELINE_PROMPT.format(question=query))
    else:
        baseline_answer = "*Baseline skipped.*"

    if not DB_READY:
        status_msg = "⚠️ ChromaDB index not found. Run notebook 02 first."

    comparison_visible = mode == "RAG vs Baseline (compare)"

    return chunks_md, rag_answer, baseline_answer, gr.update(visible=comparison_visible)


# ---------------------------------------------------------------------------
# Gradio UI
# ---------------------------------------------------------------------------

DESCRIPTION = """
# Cybersecurity Incident Response RAG System

Ask any incident response question. The system retrieves relevant passages from
**NIST SP 800-61r2**, **CISA advisories**, **Stack Exchange InfoSec**, and
**MITRE ATT&CK**, then generates actionable guidelines grounded in those sources.
"""

with gr.Blocks(title="Cyber IR RAG") as demo:

    gr.Markdown(DESCRIPTION)

    with gr.Row():
        db_info = f"**Knowledge base:** {DOC_COUNT:,} chunks indexed" if DB_READY else "**Knowledge base:** not ready — run notebook 02 first"
        gr.Markdown(db_info)

    gr.Markdown("---")

    with gr.Row():
        with gr.Column(scale=3):
            query_box = gr.Textbox(
                label="Your cybersecurity question",
                placeholder="e.g. What are the first steps when detecting a ransomware infection?",
                lines=3,
            )
        with gr.Column(scale=1):
            mode_radio = gr.Radio(
                choices=["RAG only", "Baseline only", "RAG vs Baseline (compare)"],
                value="RAG only",
                label="Mode",
            )
            top_k_slider = gr.Slider(
                minimum=1, maximum=5, value=3, step=1,
                label="Top-K chunks to retrieve",
            )

    submit_btn = gr.Button("Generate Guidelines", variant="primary")

    gr.Examples(
        examples=EXAMPLE_QUERIES,
        inputs=query_box,
        label="Example practitioner queries",
    )

    gr.Markdown("---")

    with gr.Row():
        with gr.Column():
            gr.Markdown("### Retrieved Context")
            chunks_out = gr.Markdown(value="*Results will appear here.*")

        with gr.Column():
            gr.Markdown("### RAG Guidelines")
            rag_out = gr.Markdown(value="*Results will appear here.*")

    with gr.Row(visible=False) as baseline_row:
        with gr.Column():
            gr.Markdown("### Baseline Guidelines (no retrieval)")
            baseline_out = gr.Markdown(value="")

    submit_btn.click(
        fn=run_query,
        inputs=[query_box, mode_radio, top_k_slider],
        outputs=[chunks_out, rag_out, baseline_out, baseline_row],
    )

    query_box.submit(
        fn=run_query,
        inputs=[query_box, mode_radio, top_k_slider],
        outputs=[chunks_out, rag_out, baseline_out, baseline_row],
    )

    gr.Markdown(
        "---\n*Sources: NIST SP 800-61r2 · CISA Advisories · Stack Exchange InfoSec · MITRE ATT&CK*"
    )

# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("\nStarting Cyber IR RAG web interface…")
    print("Open http://localhost:7860 in your browser.\n")
    demo.launch(server_name="0.0.0.0", server_port=7860, share=False, theme=gr.themes.Soft())
