# RAG System for Cybersecurity Incident Response Guidelines

A Retrieval-Augmented Generation (RAG) system that provides contextual answers to cybersecurity incident response queries using curated knowledge from NIST SP 800-61r2, CISA advisories, MITRE ATT&CK, and Stack Exchange Security.

---

## System Requirements

- **Python**: 3.10 or higher
- **RAM**: 16 GB recommended (8 GB minimum)
- **Disk**: ~5 GB for Ollama model + ~1 GB for embeddings and vector store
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

Pull the llama3.1:8b model (do this once — ~4.7 GB download):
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

Run each notebook top-to-bottom before opening the next one.

| Notebook | Description | Est. Time |
|----------|-------------|-----------|
| `01_data_collection.ipynb` | Scrapes/downloads NIST, CISA, MITRE ATT&CK, Stack Exchange | 5–15 min |
| `02_preprocessing_and_indexing.ipynb` | Cleans, chunks, embeds, and stores in ChromaDB | 10–20 min |
| `03_rag_pipeline.ipynb` | Runs RAG and baseline queries, saves answers | 10–20 min |
| `04_evaluation_ragas.ipynb` | Evaluates with RAGAS metrics | 15–30 min |
| `05_analysis_and_results.ipynb` | Generates charts and written analysis | 2–5 min |

---

## Quick Start for Demo

If Ollama is already running and data was previously collected:

```bash
# Skip notebook 01 if data/raw/ already contains files
# Skip notebook 02 if data/chroma_db/ already exists

jupyter notebook notebooks/03_rag_pipeline.ipynb
```

To verify everything is in place:
```bash
python -c "import chromadb; c = chromadb.PersistentClient('./data/chroma_db'); print(c.list_collections())"
```

---

## Project Structure

```
RAG design/
├── notebooks/                  # Jupyter notebooks (run in order)
│   ├── 01_data_collection.ipynb
│   ├── 02_preprocessing_and_indexing.ipynb
│   ├── 03_rag_pipeline.ipynb
│   ├── 04_evaluation_ragas.ipynb
│   └── 05_analysis_and_results.ipynb
├── src/                        # Reusable Python modules
│   ├── data_collector.py       # Data fetching utilities
│   ├── preprocessor.py         # Text cleaning and chunking
│   ├── retriever.py            # ChromaDB retrieval interface
│   ├── generator.py            # Ollama LLM interface
│   └── evaluator.py            # RAGAS evaluation helpers
├── data/
│   ├── raw/                    # Raw downloaded data (JSON/PDF/HTML)
│   ├── processed/              # Cleaned chunks as JSON
│   └── chroma_db/              # ChromaDB persistent vector store
├── results/
│   └── evaluation_results.json # RAGAS scores output
├── requirements.txt
└── README.md
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `Connection refused` on Ollama calls | Run `ollama serve` in a terminal |
| `Model not found: llama3.1:8b` | Run `ollama pull llama3.1:8b` |
| CISA scraping returns 0 advisories | CISA may block scrapers; the notebook falls back to synthetic data |
| ChromaDB import error | `pip install chromadb>=0.5.0` |
| RAGAS API error | Check ragas version: `pip show ragas` — notebook handles v0.1 and v0.2 |

---

## Academic Notes

- All data sources are publicly available and free to use for research
- No API keys are required
- The LLM (llama3.1:8b via Ollama) runs entirely locally — no data leaves your machine
- RAGAS evaluation uses LLM-as-judge (llama3.1:8b) for fairness metrics
