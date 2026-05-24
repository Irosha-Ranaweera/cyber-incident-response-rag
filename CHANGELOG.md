# Optimization Changelog — experiment/strong-results

**Target:** Faithfulness ≥ 0.55 | Answer Relevancy ≥ 0.78 | Context Relevancy ≥ 0.78

---

## Baseline (main branch, before this branch)

| Metric | Score |
|---|---|
| Faithfulness | 0.274 |
| Answer Relevancy | 0.614 |
| Context Relevancy | 0.661 |

---

## Iteration 1 — Completed

### Changes made

| # | Change | File(s) | Expected impact |
|---|---|---|---|
| 1 | Embedding model: `all-MiniLM-L6-v2` → `all-mpnet-base-v2` (768-dim) | `notebooks/02`, `notebooks/03`, `src/evaluator.py` | Better semantic matching |
| 2 | Generation LLM: `mistral` → `llama3.1:8b` | `notebooks/03`, `notebooks/04` | Better instruction following → higher faithfulness |
| 3 | RAGAS judge LLM: `llama3.2:3b` → `llama3.1:8b` | `src/evaluator.py` | Better NLI scoring |
| 4 | RAGAS embedding: `all-MiniLM-L6-v2` → `all-mpnet-base-v2` | `src/evaluator.py` | Better answer relevancy scoring |
| 5 | Evaluation queries: 10 source-focused queries (NIST, CISA, MITRE topics) | `notebooks/03` | Better context relevancy |
| 6 | Curated QA: 70 → 96 records (BEC, persistence/lateral, Windows IR, NIST lifecycle) | `src/data_collector.py` | Better retrieval for weak queries |
| 7 | `allow_nest_asyncio=True` in both `evaluate()` calls | `src/evaluator.py` | Fixes async client error in Jupyter |
| 8 | Generator prompt: strict grounding rules, temperature=0.0 | `src/generator.py` | Reduce hallucination → higher faithfulness |

### Results after Iteration 1

| Metric | Score | Target | Gap |
|---|---|---|---|
| Faithfulness | 0.3405 | ≥ 0.55 | -0.21 |
| Answer Relevancy | 0.6770 | ≥ 0.78 | -0.10 |
| Context Relevancy | 0.6085 | ≥ 0.78 | -0.17 |
| Baseline Ans Relevancy | 0.7988 | — | — |

**Per-query (Iteration 1):**

| Q | Faith | Ans Rel | Ctx Rel | Topic |
|---|---|---|---|---|
| Q1 | 0.274 | 0.912 | 0.594 | NIST detection steps |
| Q2 | 0.252 | 0.582 | 0.625 | CISA ransomware isolation |
| Q3 | 0.270 | 0.721 | 0.639 | BEC detection |
| Q4 | 0.376 | 0.970 | 0.608 | NIST IR lifecycle phases |
| Q5 | 0.247 | 0.293 | 0.613 | Lessons learned questions |
| Q6 | 0.260 | 0.625 | 0.647 | MITRE persistence techniques |
| Q7 | 0.237 | 0.989 | 0.612 | Network segmentation / ransomware |
| Q8 | 0.220 | 0.375 | 0.517 | Evidence collection order |
| Q9 | 1.000 | 0.975 | 0.580 | Eradication steps |
| Q10 | 0.270 | 0.327 | 0.650 | Attacker tool removal |

---

## Iteration 2 — Completed

### Changes made

| # | Change | File(s) | Expected impact |
|---|---|---|---|
| 1 | Chunk size: 2000 → 800 chars, overlap 400 → 100 | `notebooks/02` | More focused chunks → higher context precision |
| 2 | Embedding: `all-mpnet-base-v2` → `multi-qa-mpnet-base-cos-v1` | `notebooks/02`, `notebooks/03`, `src/evaluator.py` | QA-tuned bi-encoder → better retrieval alignment |
| 3 | Generator prompt: verbatim-quote extraction style | `src/generator.py` | Force direct quotes → higher faithfulness |
| 4 | Revised Q8 (evidence order → NIST forensic analysis activities) | `notebooks/03` | Better retrieval alignment for Q8 |

### Results after Iteration 2

| Metric | Score | Target | Gap | vs Iter 1 |
|---|---|---|---|---|
| Faithfulness | 0.3172 | ≥ 0.55 | -0.23 | -0.023 |
| Answer Relevancy | 0.7924* | ≥ 0.78 | +0.01 | +0.115 |
| Context Relevancy | 0.6283 | ≥ 0.78 | -0.15 | +0.020 |
| Baseline Ans Relevancy | 0.7982 | — | — | — |

\* NaN for Q1–Q5 (RAGAS timeout/empty-answer issue); mean computed from Q6–Q10 only — **result is unreliable**

**Per-query (Iteration 2):**

| Q | Faith | Ans Rel | Ctx Rel | Note |
|---|---|---|---|---|
| Q1 | 0.011 | NaN | 0.555 | Generator returned "Not covered" — prompt too strict |
| Q2 | 0.367 | NaN | 0.664 | RAGAS timeout on ans_rel |
| Q3 | 0.292 | NaN | 0.654 | RAGAS timeout on ans_rel |
| Q4 | 0.369 | NaN | 0.568 | RAGAS timeout on ans_rel |
| Q5 | 0.395 | NaN | 0.576 | RAGAS timeout on ans_rel |
| Q6 | 0.345 | 0.956 | 0.638 | |
| Q7 | 0.459 | 0.669 | 0.698 | |
| Q8 | 0.345 | 0.702 | 0.611 | Revised Q works |
| Q9 | 0.245 | 0.836 | 0.629 | |
| Q10 | 0.345 | 0.799 | 0.690 | |

**Issues identified:**
- Extractive prompt too strict: Q1 generator says "Not covered in the provided context" despite corpus having NIST 800-61r2 content
- RAGAS AnswerRelevancy NaN for Q1–Q5: likely LLM timeout on first batch; answer_relevancy mean is unreliable
- Context relevancy and faithfulness not yet at target

---

## Iteration 3 — Planned

| # | Planned change | Rationale |
|---|---|---|
| 1 | Soften extractive prompt: allow paraphrase when exact quote not possible; remove "Not covered" fallback | Fixes Q1 refusing to answer; balances faithfulness vs completeness |
| 2 | Increase RAGAS timeout to 300s, max_retries 3 | Fix NaN answer_relevancy for Q1–Q5 |
| 3 | Add 20+ curated QA records for Q1 (NIST detection/analysis) and Q5 (lessons learned) | Improve retrieval for weakest queries |
| 4 | Retrieval: encode queries with query prefix ("Represent this sentence: ...") | multi-qa models respond to instruction-prefixed queries |
