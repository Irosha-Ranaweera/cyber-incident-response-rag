#!/bin/bash
# run_eval.sh — execute notebooks 02, 03, 04 in order and report scores
set -e

NBCONVERT="/Library/Frameworks/Python.framework/Versions/3.11/bin/jupyter-nbconvert"
NB_DIR="/Users/avishka/Documents/RAG design/notebooks"
PROJ="/Users/avishka/Documents/RAG design"

export PYTHONPATH="$PROJ/src:$PYTHONPATH"

echo "========================================"
echo " RAG Evaluation Pipeline"
echo "========================================"

echo ""
echo "[1/3] Rebuilding ChromaDB index (notebook 02)..."
"$NBCONVERT" \
  --to notebook --execute --inplace \
  --ExecutePreprocessor.timeout=3600 \
  --ExecutePreprocessor.kernel_name=python3 \
  "$NB_DIR/02_preprocessing_and_indexing.ipynb" 2>&1
echo "  Done."

echo ""
echo "[2/3] Running RAG + baseline pipeline (notebook 03)..."
"$NBCONVERT" \
  --to notebook --execute --inplace \
  --ExecutePreprocessor.timeout=3600 \
  --ExecutePreprocessor.kernel_name=python3 \
  "$NB_DIR/03_rag_pipeline.ipynb" 2>&1
echo "  Done."

echo ""
echo "[3/3] Running RAGAS evaluation (notebook 04)..."
"$NBCONVERT" \
  --to notebook --execute --inplace \
  --ExecutePreprocessor.timeout=3600 \
  --ExecutePreprocessor.kernel_name=python3 \
  "$NB_DIR/04_evaluation_ragas.ipynb" 2>&1
echo "  Done."

echo ""
echo "========================================"
echo " Results"
echo "========================================"
python3 -c "
import json
with open('$PROJ/results/evaluation_results.json') as f:
    data = json.load(f)
rag = data.get('rag_summary', {})
base = data.get('baseline_summary', {})
print(f'RAG Faithfulness      : {rag.get(\"faithfulness\",{}).get(\"mean\",\"N/A\")}')
print(f'RAG Answer Relevancy  : {rag.get(\"answer_relevancy\",{}).get(\"mean\",\"N/A\")}')
print(f'RAG Context Relevancy : {rag.get(\"context_relevancy\",{}).get(\"mean\",\"N/A\")}')
print(f'Baseline Ans Relevancy: {base.get(\"answer_relevancy\",{}).get(\"mean\",\"N/A\")}')
"
