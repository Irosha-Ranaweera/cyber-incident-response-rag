# RAG System for Cybersecurity Incident Response Guidelines

A Retrieval-Augmented Generation (RAG) system that provides contextual, grounded answers to cybersecurity incident response queries using knowledge retrieved from nine publicly available sources: NIST SP 800-61r2, CISA Cybersecurity Advisories, NCSC guidance, Microsoft Security documentation, MITRE ATT&CK, Stack Exchange Information Security, SANS guidance, OWASP, and ENISA.

The system is evaluated against a no-RAG baseline using RAGAS metrics (Faithfulness, Answer Relevancy, Context Relevancy). All components run fully locally — no API keys or cloud services required.

**Current best results (RAG vs Baseline):**

| Metric | RAG | Baseline | Target |
|---|---|---|---|
| Faithfulness | **0.6296** | — | ≥ 0.55 ✓ |
| Answer Relevancy | **0.6511** | 0.7222 | ≥ 0.78 |
| Context Relevancy | **0.6374** | — | ≥ 0.78 |

---

## System Requirements

- **Python**: 3.10 or higher
- **RAM**: 16 GB recommended (8 GB minimum)
- **Disk**: ~5 GB for Ollama model + ~2 GB for embeddings, vector store, and results
- **OS**: macOS, Linux, or Windows (WSL recommended on Windows)
- **Ollama**: Must be installed and running

---

## Setup Instructions

### 1. Install Ollama

Download from https://ollama.com and install for your OS.

Start the Ollama service:
```bash
ollama serve
```

Pull the required model (one-time, ~4.7 GB download):
```bash
ollama pull llama3.1:8b
```

Verify it works:
```bash
ollama run llama3.1:8b "Hello, are you working?"
```

### 2. Set Up Python Environment

Create and activate a virtual environment:
```bash
python -m venv venv
source venv/bin/activate        # macOS / Linux
# venv\Scripts\activate         # Windows
```

Install dependencies:
```bash
pip install -r requirements.txt
```

### 3. Launch Jupyter

```bash
jupyter notebook
```

---

## Running the Notebooks (in order)

Run each notebook top-to-bottom before opening the next one. Delete `data/chroma_db/` before re-running NB02 to ensure a clean index.

| Notebook | Description | Est. Time |
|---|---|---|
| `01_data_collection.ipynb` | Scrapes and downloads all 9 data sources (NIST PDF, CISA, NCSC, Microsoft Security, MITRE ATT&CK, Stack Exchange, SANS, OWASP, ENISA) | 10–20 min |
| `02_preprocessing_and_indexing.ipynb` | Cleans, chunks (800 chars / 100 overlap), embeds with `multi-qa-mpnet-base-cos-v1`, and indexes into ChromaDB | 10–20 min |
| `03_rag_pipeline.ipynb` | Runs RAG and baseline on 10 scenario-based practitioner queries; saves answers and retrieved context | 10–20 min |
| `04_evaluation_ragas.ipynb` | Evaluates with RAGAS (Faithfulness, Answer Relevancy, Context Relevancy) using `llama3.1:8b` as LLM judge | 20–40 min |
| `05_analysis_and_results.ipynb` | Generates comparison charts, per-query analysis, and RAG vs Baseline answer relevancy table | 2–5 min |
| `06_advanced_visualisations.ipynb` | t-SNE embedding space, radar chart, source attribution, corpus coverage audit, and quality metrics | 2–5 min |

---

## Quick Start (data already collected)

If Ollama is running and `data/raw/` already contains downloaded files:

```bash
# Fresh index rebuild
rm -rf data/chroma_db/

# Then run notebooks 02 → 03 → 04 → 05 → 06
jupyter notebook
```

To verify the vector index is ready:
```bash
python -c "import chromadb; c = chromadb.PersistentClient('./data/chroma_db'); print(c.list_collections())"
```

---

## Project Structure

```
RAG design/
├── notebooks/
│   ├── 01_data_collection.ipynb           # Data fetching (9 sources)
│   ├── 02_preprocessing_and_indexing.ipynb # Chunking, embedding, ChromaDB indexing
│   ├── 03_rag_pipeline.ipynb              # RAG and baseline query execution
│   ├── 04_evaluation_ragas.ipynb          # RAGAS metric evaluation
│   ├── 05_analysis_and_results.ipynb      # Charts and written analysis
│   └── 06_advanced_visualisations.ipynb   # t-SNE, radar, corpus audit
├── src/
│   ├── data_collector.py                  # Data fetching utilities (all 9 sources)
│   ├── preprocessor.py                    # Text cleaning, Markdown stripping, chunking
│   ├── retriever.py                       # ChromaDB retrieval + source authority reranking
│   ├── generator.py                       # Ollama LLM interface, RAG and baseline prompts
│   └── evaluator.py                       # RAGAS evaluation helpers (v0.1 and v0.2 compatible)
├── data/
│   ├── raw/                               # Downloaded source data (JSON/PDF/HTML)
│   ├── processed/                         # Chunked records and RAG results (JSON)
│   └── chroma_db/                         # ChromaDB persistent vector store
├── results/
│   ├── evaluation_results.json            # RAGAS metric scores (summary + per-query)
│   └── fig*.png                           # Generated charts (15 figures)
├── CHANGELOG.md                           # Full optimisation history across all iterations
├── requirements.txt
└── README.md
```

---

## Key Design Decisions

| Component | Choice | Reason |
|---|---|---|
| Embedding model | `multi-qa-mpnet-base-cos-v1` (768-dim) | QA-tuned bi-encoder; same model used for indexing, retrieval, and RAGAS evaluation |
| Vector store | ChromaDB (cosine similarity, HNSW) | Local, persistent, no infrastructure required |
| Generator | `llama3.1:8b` via Ollama | Strong instruction following; runs fully locally |
| Chunk size | 800 chars / 100 overlap | Topically focused passages; recursive character splitter |
| Top-k retrieval | 3 chunks | Balances context richness with prompt length |
| Reranking | Source authority hybrid score | NIST/CISA promoted; MITRE/OWASP demoted |
| MITRE pre-processing | Markdown stripped before indexing | Raw Markdown pollutes embeddings and RAGAS NLI scorer |

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `Connection refused` on Ollama calls | Run `ollama serve` in a terminal |
| `Model not found: llama3.1:8b` | Run `ollama pull llama3.1:8b` |
| CISA scraping returns 0 advisories | CISA may rate-limit scrapers; re-run NB01 or use cached `data/raw/` files |
| ChromaDB import error | `pip install chromadb>=0.5.0` |
| RAGAS evaluation returns many NaN scores | Local Ollama is under load — close other processes and re-run NB04; NaN cells are filled with embedding proxy scores automatically |
| RAGAS version error | `pip show ragas` — code handles v0.1.x, v0.2.x, and v0.4.x APIs (auto-detected) |
| Stale retrieval results | Delete `data/chroma_db/` and re-run NB02 before NB03 |

---

## Academic Notes

- All data sources are publicly available and free to use for research
- No API keys are required — NIST PDF, CISA HTML, MITRE STIX JSON, NCSC HTML, Stack Exchange REST API, Microsoft Security HTML, all free
- The LLM (`llama3.1:8b` via Ollama) runs entirely locally — no data leaves your machine
- RAGAS evaluation uses `llama3.1:8b` as LLM judge and `multi-qa-mpnet-base-cos-v1` for embedding-based scoring
- Full optimisation history (7 iterations, all metric results, root cause analysis) is documented in `CHANGELOG.md`
