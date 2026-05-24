# RAG Iteration Analytics — Cybersecurity Incident Response System
**Branch:** experiment/strong-results
**Targets:** Faithfulness ≥ 0.55 | Answer Relevancy ≥ 0.78 | Context Relevancy ≥ 0.78
**Generated:** 2026-05-24

---

## Experiment Timeline Overview

Two early model-comparison experiments (Exp A and Exp B) were run before the systematic iteration sequence began. They used scenario-based queries and `all-MiniLM-L6-v2` embedding. The iteration sequence (Iter 1–7) then started from scratch with source-focused queries and progressively upgraded components.

| Phase | What it was |
|---|---|
| **Exp A** | Early mistral + MiniLM run; scenario queries; real RAGAS evaluation |
| **Exp B** | llama3.2:3b generator/judge + MiniLM; same scenario queries; model size comparison |
| **Baseline** | Pre-branch state on main; mistral + MiniLM; source-focused queries; 70 curated QA in index |
| **Iter 1–7** | Systematic optimisation sequence on experiment/strong-results branch |

---

## Section 1: Iteration Configuration Table

All iterations share: retrieval top_k = 3, corpus of real source documents (NIST SP 800-61r2, CISA advisories, MITRE ATT&CK, NCSC, Microsoft Security, Stack Exchange, SANS, OWASP).

| Parameter | Exp A | Exp B | Baseline | Iter 1 | Iter 2 | Iter 3 | Iter 4 | Iter 5 | Iter 6 | Iter 7 |
|---|---|---|---|---|---|---|---|---|---|---|
| Embedding model | all-MiniLM-L6-v2 | = | = | → all-mpnet-base-v2 | → multi-qa-mpnet-base-cos-v1 | = | = | = | = (standardised everywhere) | = |
| Generator LLM | mistral | → llama3.2:3b | mistral | → llama3.1:8b (temp=0.0) | = | = | = | = | = | = |
| RAGAS judge LLM | mistral | → llama3.2:3b | llama3.2:3b | → llama3.1:8b | = | = | = | = | = | = |
| Chunk size (chars) | 2000 | = | = | = | → 800 | = | = | = | = | = |
| Chunk overlap (chars) | 400 | = | = | = | → 100 | = | = | = | = | = |
| Retrieval top_k | 3 | = | = | = | = | = | = | = | = | = |
| Corpus (curated QA in index?) | No | = | Yes (~70 records) | → Yes (~96 records) | = | → Yes (~109 records) | → No (excluded) | = | = | = |
| Query type | Scenario-based | = | Source-focused (NIST/CISA named) | = (10 revised source-focused) | = (Q8 revised) | = | → Strict source-named (remapped to docs) | → Scenario-based practitioner | = | = |
| Prompt style | Standard grounded RAG | = | Standard grounded RAG | → Strict grounding, temp=0.0, [Source N] | → Verbatim-quote extractive | → Softened: paraphrase allowed, no refusal | = | → Rule 4: Answer ONLY the specific question | = | → Rules 5–7 rewritten: mirror key terms, no meta-commentary, no preamble |
| Markdown stripping (MITRE) | No | = | = | = | = | = | = | → Yes | = | = |
| Citation stripping before RAGAS | No | = | = | = | = | = | = | = | = | → Yes (strip_citations() at eval time) |
| Compound-question instruction | No | = | = | = | = | = | = | = | = | → Yes |
| RAGAS timeout (s) / retries | 120 / 2 | = | = | = | = | → 300 / 3 | = | = | = | = |
| Notable changes | First real RAGAS eval; mistral generator | Model size comparison: 3b vs mistral | Pre-experiment state on main branch | Major LLM+embed upgrade; QA expanded | Smaller chunks; QA-tuned embed; extractive prompt → NaN Q1–Q5 | Fixed refusal prompt; timeout raised; corpus expanded | Removed curated QA from index (fixed circular eval); queries remapped to real docs | Scenario queries; MITRE Markdown cleaned; dead code removed | Embedding standardised across retrieval + RAGAS judge | Prompt hardened: vocabulary mirroring; preamble removed; citation tokens stripped before RAGAS |

---

## Section 2: Metrics Results Table

**Targets:** Faithfulness ≥ 0.55 | Answer Relevancy ≥ 0.78 | Context Relevancy ≥ 0.78

**Reliability notes:**
- Exp A / Exp B used scenario-based queries; Baseline / Iter 1–4 used source-focused queries; Iter 5–7 use scenario-based queries again — cross-iteration answer relevancy comparisons should account for query-set differences.
- Exp B baseline faithfulness (0.453) and context relevancy (0.000) are anomalous — likely a RAGAS evaluation artefact for the no-retrieval baseline condition in that code version.
- Iter 2 Answer Relevancy (0.7924) is unreliable: computed from Q6–Q10 only (Q1–Q5 returned NaN due to RAGAS timeout on extractive-style empty answers).
- Iter 3 faithfulness (0.6799) was methodologically invalid — curated QA circular retrieval inflated scores artificially. Fixed in Iter 4.
- Iter 4 has two runs due to LLM non-determinism and timeout fallback differences; both are reported.

| Metric | Exp A | Exp B | Baseline | Iter 1 | Iter 2 | Iter 3 | Iter 4 R1 | Iter 4 R2 | Iter 5 | Iter 6 | Iter 7 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| RAG Faithfulness | 0.4212 | 0.7820 | 0.2740 | 0.3405 | 0.3172 | 0.6799† | 0.7809 | 0.5957 | 0.6567 | 0.5816 | 0.5776§ |
| RAG Answer Relevancy | 0.7962 | 0.7567 | 0.6140 | 0.6770 | 0.7924‡ | 0.6308 | 0.5978 | 0.5935 | 0.5620 | 0.6373 | 0.5987§ |
| RAG Context Relevancy | 0.5585 | 0.6821 | 0.6610 | 0.6085 | 0.6283 | 0.6281 | 0.4643 | 0.5615 | 0.6651 | 0.7050 | 0.6374§ |
| Baseline Answer Relevancy | 0.6295 | 0.6214 | 0.6140 | 0.7988 | 0.7982 | 0.7898 | 0.8529 | 0.8388 | 0.7398 | 0.7316 | 0.7216§ |
| Faithfulness ≥ 0.55? | ✗ | ✓ | ✗ | ✗ | ✗ | ✓† | ✓ | ✓ | ✓ | ✓ | ✓§ |
| Answer Relevancy ≥ 0.78? | ✓ | ✗ | ✗ | ✗ | ✓‡ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| Context Relevancy ≥ 0.78? | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |

† Iter 3 faithfulness target technically met but result was methodologically invalid (curated QA circular retrieval).
‡ Iter 2 answer relevancy is unreliable (Q1–Q5 NaN; mean computed from Q6–Q10 only).
§ Iter 7 Run 2: re-evaluated after fixing remaining embed model mismatch in NB04 Cell 13 (fallback SentenceTransformer `all-mpnet-base-v2` → `multi-qa-mpnet-base-cos-v1`). Iter 7 Run 1 scores: Faith=0.6038, AR=0.5910, CR=0.7050. Score differences reflect the embed fix plus LLM non-determinism.

### Delta from Baseline to Latest Valid (Iter 7 Run 2)

| Metric | Baseline | Iter 7 R2 | Absolute Delta | Target Gap (Iter 7 R2) |
|---|---|---|---|---|
| RAG Faithfulness | 0.274 | 0.5776 | +0.304 | met (+0.028 above target) |
| RAG Answer Relevancy | 0.614 | 0.5987 | -0.015 | -0.181 |
| RAG Context Relevancy | 0.661 | 0.6374 | -0.024 | -0.143 |

---

## Section 3: Per-Query Breakdown

**Scenario queries (Exp A, Exp B, Iter 5, Iter 6, Iter 7):**
- Q1 = Spear-phishing at mid-sized enterprise
- Q2 = Ransomware first response steps
- Q3 = PII breach containment
- Q4 = Incident response plan for small organisation
- Q5 = Post-incident review and lessons learned
- Q6 = Stakeholder notification (who + what to share)
- Q7 = Vulnerability prioritisation during active incident
- Q8 = Evidence preservation for forensic analysis
- Q9 = Safe system recovery and reinfection prevention
- Q10 = IR effectiveness metrics

**Source-focused queries (Baseline, Iter 1–4):** Different query set — not directly comparable to scenario queries above. Q labels below follow the CHANGELOG per-iteration definitions.

### Answer Relevancy per query

| Query | Exp A | Exp B | Iter 1 | Iter 2 | Iter 3 | Iter 4 R1 | Iter 4 R2 | Iter 5 | Iter 6 | Iter 7 R2§ |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1 | 0.852 | 0.656 | 0.912 | NaN | 0.930 | 0.967 | 0.967 | 0.445 | 0.566 | 0.505 |
| Q2 | 0.825 | 0.912 | 0.582 | NaN | 0.760 | 0.993 | 0.993 | 0.559 | 0.814 | 0.663 |
| Q3 | 0.876 | 0.875 | 0.721 | NaN | 0.781 | 0.702 | 0.702 | 0.268 | 0.554 | 0.666 |
| Q4 | 0.865 | 0.707 | 0.970 | NaN | 0.967 | 0.318 | 0.318 | 0.907 | 0.907 | 0.677 |
| Q5 | 0.599 | 0.699 | 0.293 | NaN | 0.257 | 0.000 | 0.000 | 0.815 | 0.630 | 0.667 |
| Q6 | 0.868 | 0.700 | 0.625 | 0.956 | 0.819 | 0.956 | 0.956 | 0.466 | 0.462 | 0.557 |
| Q7 | 0.874 | 0.732 | 0.989 | 0.669 | 0.669 | 0.992 | 0.949 | 0.512 | 0.789 | 0.735 |
| Q8 | 0.734 | 0.792 | 0.375 | 0.702 | 0.000 | 0.203 | 0.203 | 0.517 | 0.565 | 0.566 |
| Q9 | 0.705 | 0.767 | 0.975 | 0.836 | 0.907 | 0.000 | 0.000 | 0.534 | 0.534 | 0.512 |
| Q10 | 0.763 | 0.729 | 0.327 | 0.799 | 0.217 | 0.846 | 0.846 | 0.596 | 0.553 | 0.440 |
| **Mean** | **0.796** | **0.757** | **0.677** | **0.792‡** | **0.631** | **0.598** | **0.594** | **0.562** | **0.637** | **0.599** |

Note: Iter 1–4 Q labels map to different queries than Exp A/B and Iter 5–6. NaN = RAGAS timeout.

### Faithfulness per query

| Query | Exp A | Exp B | Iter 1 | Iter 2 | Iter 3 | Iter 4 R1 | Iter 4 R2 | Iter 5 | Iter 6 | Iter 7 R2§ |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1 | 0.322 | 0.731 | 0.274 | 0.011 | 0.431 | 0.923 | 0.545 | 1.000 | 0.261 | 0.800 |
| Q2 | 0.358 | 0.933 | 0.252 | 0.367 | 0.429 | 1.000 | 0.355 | 0.459 | 0.382 | 1.000 |
| Q3 | 0.366 | 0.856 | 0.270 | 0.292 | 1.000 | 1.000 | 1.000 | 1.000 | 0.875 | 0.342 |
| Q4 | 0.413 | 0.810 | 0.376 | 0.369 | 0.404 | 0.857 | 0.444 | 0.333 | 0.857 | 0.778 |
| Q5 | 0.357 | 0.655 | 0.247 | 0.395 | 1.000 | 0.667 | 0.250 | 0.590 | 0.306 | 0.534 |
| Q6 | 0.357 | 0.655 | 0.260 | 0.345 | 0.487 | 1.000 | 1.000 | 0.182 | 0.583 | 0.579 |
| Q7 | 0.382 | 0.620 | 0.237 | 0.459 | 0.448 | 0.403 | 0.403 | 0.515 | 0.857 | 0.349 |
| Q8 | 0.312 | 0.903 | 0.220 | 0.345 | 1.000 | 0.293 | 0.293 | 0.889 | 0.269 | 0.229 |
| Q9 | 1.000 | 0.810 | 1.000 | 0.245 | 1.000 | 0.667 | 0.667 | 0.600 | 0.800 | 0.875 |
| Q10 | 0.344 | 0.848 | 0.270 | 0.345 | 0.600 | 1.000 | 1.000 | 1.000 | 0.625 | 0.289 |
| **Mean** | **0.421** | **0.782** | **0.341** | **0.317** | **0.680** | **0.781** | **0.596** | **0.657** | **0.582** | **0.578** |

### Context Relevancy per query

| Query | Exp A | Exp B | Iter 1 | Iter 2 | Iter 3 | Iter 4 R1 | Iter 4 R2 | Iter 5 | Iter 6 | Iter 7 R2§ |
|---|---|---|---|---|---|---|---|---|---|---|
| Q1 | 0.615 | 0.752 | 0.594 | 0.555 | 0.595 | 0.418 | 0.418 | 0.544 | 0.523 | 0.523 |
| Q2 | 0.550 | 0.596 | 0.625 | 0.664 | 0.664 | 0.679 | 0.679 | 0.737 | 0.736 | 0.736 |
| Q3 | 0.510 | 0.646 | 0.639 | 0.654 | 0.654 | 0.703 | 0.703 | 0.546 | 0.556 | 0.556 |
| Q4 | 0.520 | 0.671 | 0.608 | 0.568 | 0.679 | 0.542 | 0.542 | 0.618 | 0.722 | 0.722 |
| Q5 | 0.579 | 0.701 | 0.613 | 0.576 | 0.642 | 0.579 | 0.579 | 0.521 | 0.643 | 0.643 |
| Q6 | 0.532 | 0.809 | 0.647 | 0.638 | 0.638 | 0.410 | 0.410 | 0.569 | 0.641 | 0.641 |
| Q7 | 0.563 | 0.616 | 0.612 | 0.698 | 0.698 | 0.451 | 0.451 | 0.537 | 0.613 | 0.613 |
| Q8 | 0.543 | 0.720 | 0.517 | 0.611 | 0.712 | 0.529 | 1.000 | 0.579 | 0.617 | 0.617 |
| Q9 | 0.672 | 0.745 | 0.580 | 0.630 | 1.000 | 0.000 | 0.000 | 1.000 | 1.000 | 0.640 |
| Q10 | 0.501 | 0.565 | 0.650 | 0.690 | 0.000 | 0.333 | 0.833 | 1.000 | 1.000 | 0.684 |
| **Mean** | **0.559** | **0.682** | **0.608** | **0.628** | **0.628** | **0.464** | **0.562** | **0.665** | **0.705** | **0.637** |

---

## Section 4: Key Observations

- **The early experiments (Exp A mistral, Exp B llama3.2:3b) reveal that smaller, faster models with scenario-based queries achieved surprisingly competitive scores.** Exp B (llama3.2:3b) hit faithfulness 0.782 and answer relevancy 0.757 using scenario queries and the basic MiniLM embedding — better than most subsequent iterations on faithfulness. This was likely driven by the model's more concise, directly phrased outputs rather than better grounding. The systematic iteration sequence that followed changed too many things at once (model + embedding + queries + corpus) making the Exp A/B results non-directly comparable, but they serve as an early upper-bound reference for scenario-query performance.

- **Faithfulness was the first target met and has remained met from Iter 4 onwards.** The most decisive change was removing curated QA records from the ChromaDB index in Iter 4, which forced genuine document grounding. Iter 3's faithfulness of 0.68 appeared impressive but was methodologically invalid — the index contained synthetic QA records written to match the evaluation queries. After correction, genuine faithfulness stabilised between 0.58–0.78 across Iter 4–6, consistently above the 0.55 target.

- **Answer relevancy is the hardest metric to close and remains at 0.637 after Iter 6 (gap: -0.143).** Its trajectory has been counter-intuitive: Exp A (mistral) hit 0.796 on scenario queries using basic MiniLM, but the systematic iterations never matched this. The move to source-focused queries in Iter 1–4 depressed answer relevancy by forcing the model to hedge around named documents. The return to scenario queries in Iter 5 helped context relevancy but hurt answer relevancy (RAGAS penalises "Based on the context…" preambles). Iter 7 directly targets this with vocabulary mirroring rules and citation stripping — the most mechanically direct intervention to date.

- **Context relevancy improved steadily once scenario-based queries replaced source-named ones**, rising from 0.464 (Iter 4 R1) to 0.665 (Iter 5) and 0.705 (Iter 6). Q9 and Q10 both hit 1.000 in Iter 5–6, confirming the ceiling is reachable for well-covered topics. Remaining drag comes from Q1 (spear-phishing, 0.523) and Q3 (PII breach, 0.556) where corpus coverage is genuinely thin — no dedicated spear-phishing enterprise advisory or PII/GDPR breach-response document is indexed.

- **LLM non-determinism and RAGAS timeout fallback introduce significant run-to-run variance.** Iter 4 R1 vs R2 faithfulness varied from 0.781 to 0.596 on identical code. This means single-run scores carry substantial measurement uncertainty; the true system capability lies in a range rather than a point estimate. Structural changes (prompt rules, citation stripping) are more reliable levers than stochastic generation adjustments because they act before the LLM judge introduces variance.
