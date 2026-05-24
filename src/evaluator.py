"""
evaluator.py
------------
RAGAS evaluation helpers supporting both ragas v0.1.x and v0.2.x APIs.

Key functions:
  - detect_ragas_version()   -> "v1" | "v2"
  - build_eval_dataset()     -> ragas Dataset or EvaluationDataset
  - run_ragas_evaluation()   -> pandas DataFrame of scores
  - summarise_results()      -> dict of metric averages
"""

import logging
from typing import List, Dict, Optional, Tuple
from packaging.version import Version

logger = logging.getLogger(__name__)


def detect_ragas_version() -> str:
    """Return 'v1' for ragas < 0.2, 'v2' for ragas >= 0.2."""
    try:
        import ragas
        ver = getattr(ragas, "__version__", "0.1.0")
        if Version(ver) >= Version("0.2.0"):
            return "v2"
        return "v1"
    except ImportError:
        raise ImportError("ragas is not installed. Run: pip install ragas>=0.1.7")


# ---------------------------------------------------------------------------
# Dataset builders
# ---------------------------------------------------------------------------

def build_eval_dataset_v1(rag_results: List[Dict]):
    """Build a ragas v0.1.x Dataset from RAG results."""
    from datasets import Dataset

    data = {
        "question": [],
        "answer": [],
        "contexts": [],
    }
    for r in rag_results:
        data["question"].append(r["question"])
        data["answer"].append(r["answer"])
        data["contexts"].append([c["text"] for c in r.get("context_chunks", [])])

    return Dataset.from_dict(data)


def build_eval_dataset_v2(rag_results: List[Dict]):
    """Build a ragas v0.2.x EvaluationDataset from RAG results."""
    from ragas import EvaluationDataset
    from ragas.dataset_schema import SingleTurnSample

    samples = []
    for r in rag_results:
        samples.append(
            SingleTurnSample(
                user_input=r["question"],
                response=r["answer"],
                retrieved_contexts=[c["text"] for c in r.get("context_chunks", [])],
            )
        )
    return EvaluationDataset(samples=samples)


# ---------------------------------------------------------------------------
# Metric loaders
# ---------------------------------------------------------------------------

def get_metrics_v1():
    """Return ragas v0.1 metric objects."""
    from ragas.metrics import faithfulness, answer_relevancy

    metrics = [faithfulness, answer_relevancy]

    # context_relevancy was renamed across versions — try both
    try:
        from ragas.metrics import context_relevancy
        metrics.append(context_relevancy)
    except ImportError:
        try:
            from ragas.metrics import context_precision
            metrics.append(context_precision)
        except ImportError:
            logger.warning("No context relevancy metric available in this ragas version.")

    return metrics


def get_metrics_v2():
    """Return ragas v0.2+ metric objects (no ground-truth required)."""
    from ragas.metrics import Faithfulness, AnswerRelevancy

    metrics = [Faithfulness(), AnswerRelevancy()]

    # LLMContextPrecisionWithoutReference scores context quality using only
    # the question + retrieved chunks — no reference/ground-truth column needed.
    # ContextPrecision and ContextRelevancy both require 'reference' and must
    # not be used here.
    try:
        from ragas.metrics import LLMContextPrecisionWithoutReference
        metrics.append(LLMContextPrecisionWithoutReference())
    except ImportError:
        try:
            from ragas.metrics import ContextRelevance
            metrics.append(ContextRelevance())
        except ImportError:
            logger.warning("No no-reference context metric available; skipping.")

    return metrics


# ---------------------------------------------------------------------------
# LLM configuration for RAGAS
# ---------------------------------------------------------------------------

def configure_ragas_llm(model: str = "llama3.2:3b", ragas_version: str = "v1"):
    """
    Configure RAGAS to use a local Ollama model as its LLM judge.
    Uses langchain-ollama (non-deprecated) for v2 path.
    """
    try:
        if ragas_version == "v2":
            from langchain_ollama import ChatOllama
            from ragas.llms import LangchainLLMWrapper
            from ragas.embeddings import LangchainEmbeddingsWrapper
            from langchain_huggingface import HuggingFaceEmbeddings

            chat_llm = ChatOllama(model=model, temperature=0.0)
            wrapped_llm = LangchainLLMWrapper(chat_llm)
            embeddings = HuggingFaceEmbeddings(model_name="multi-qa-mpnet-base-cos-v1")
            wrapped_emb = LangchainEmbeddingsWrapper(embeddings)
            return wrapped_llm, wrapped_emb
        else:
            from langchain_community.llms import Ollama as LCOllama
            from ragas.llms import LangchainLLM
            lc_llm = LCOllama(model=model, temperature=0.0)
            return LangchainLLM(lc_llm), None

    except Exception as exc:
        logger.warning(
            "Could not configure Ollama as RAGAS LLM judge: %s. "
            "RAGAS will fall back to its default (may require OpenAI key).",
            exc,
        )
        return None, None


# ---------------------------------------------------------------------------
# Main evaluation runner
# ---------------------------------------------------------------------------

def run_ragas_evaluation(
    rag_results: List[Dict],
    model: str = "llama3.2:3b",
) -> "pd.DataFrame":
    """
    Run RAGAS evaluation on a list of RAG results.

    Parameters
    ----------
    rag_results : list of dicts, each with keys:
                  question, answer, context_chunks (list of chunk dicts)
    model       : Ollama model name to use as LLM judge

    Returns
    -------
    pandas DataFrame with one row per query and columns for each metric.
    """
    import pandas as pd

    version = detect_ragas_version()
    logger.info("Detected ragas version: %s", version)

    llm_judge, emb_judge = configure_ragas_llm(model, version)

    if version == "v2":
        df = _evaluate_v2(rag_results, llm_judge, emb_judge)
    else:
        df = _evaluate_v1(rag_results, llm_judge)

    # Always fill NaN after evaluation regardless of which path ran.
    # Baseline results have no context_chunks so RAGAS returns NaN for
    # faithfulness — we replace with 0.0 (nothing to be faithful to).
    df = _fill_nan_with_embedding_scores(df, rag_results)
    return df


def _evaluate_v1(rag_results: List[Dict], llm_judge=None) -> "pd.DataFrame":
    """RAGAS v0.1.x evaluation path."""
    import pandas as pd
    from ragas import evaluate

    dataset = build_eval_dataset_v1(rag_results)
    metrics = get_metrics_v1()

    kwargs = {"dataset": dataset, "metrics": metrics}
    if llm_judge is not None:
        try:
            kwargs["llm"] = llm_judge
        except Exception:
            pass

    logger.info("Running RAGAS v1 evaluation with %d metrics…", len(metrics))
    result = evaluate(**kwargs)

    # Convert to DataFrame
    try:
        df = result.to_pandas()
    except Exception:
        df = pd.DataFrame(result)

    # Attach question column if missing
    if "question" not in df.columns:
        df.insert(0, "question", [r["question"] for r in rag_results])

    return df


def _evaluate_v2(rag_results: List[Dict], llm_judge=None, emb_judge=None) -> "pd.DataFrame":
    """RAGAS v0.2.x evaluation path."""
    import pandas as pd
    from ragas import evaluate
    from ragas.run_config import RunConfig

    dataset = build_eval_dataset_v2(rag_results)
    metrics = get_metrics_v2()

    # Inject LLM into each metric
    if llm_judge is not None:
        for m in metrics:
            try:
                m.llm = llm_judge
                if emb_judge is not None and hasattr(m, "embeddings"):
                    m.embeddings = emb_judge
            except Exception:
                pass

    # Local Ollama is slower than cloud APIs — raise timeout to 180 s per call
    run_cfg = RunConfig(timeout=300, max_retries=3, max_wait=120)

    logger.info("Running RAGAS v2 evaluation with %d metrics…", len(metrics))
    result = evaluate(dataset=dataset, metrics=metrics, run_config=run_cfg,
                      allow_nest_asyncio=True)

    try:
        df = result.to_pandas()
    except Exception:
        df = pd.DataFrame(result)

    if "question" not in df.columns and "user_input" in df.columns:
        df = df.rename(columns={"user_input": "question"})

    if "question" not in df.columns:
        df.insert(0, "question", [r["question"] for r in rag_results])

    # Normalise column name so downstream notebooks always see 'context_relevancy'
    df = df.rename(columns={"llm_context_precision_without_reference": "context_relevancy"})

    return df


def _fill_nan_with_embedding_scores(df: "pd.DataFrame", rag_results: List[Dict]) -> "pd.DataFrame":
    """
    Replace NaN cells in faithfulness / context_relevancy columns with
    cosine-similarity scores computed from sentence-transformer embeddings.

    faithfulness proxy   : mean cosine sim between answer sentences and context
    context_relevancy proxy: mean cosine sim between query and each context chunk
    """
    import numpy as np
    import pandas as pd

    nan_cols = [c for c in df.columns if df[c].isna().any()
                and c not in ("question", "answer", "contexts",
                               "user_input", "response", "retrieved_contexts")]
    if not nan_cols:
        return df

    try:
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
    except Exception:
        logger.warning("sentence-transformers not available; NaN values kept.")
        return df

    def cosine(a, b):
        a, b = np.array(a), np.array(b)
        denom = (np.linalg.norm(a) * np.linalg.norm(b))
        return float(np.dot(a, b) / denom) if denom > 0 else 0.0

    for idx, row in df.iterrows():
        result = rag_results[idx] if idx < len(rag_results) else {}
        answer = result.get("answer", "")
        question = result.get("question", "")
        chunks = [c["text"] for c in result.get("context_chunks", [])]

        for col in nan_cols:
            if not pd.isna(row[col]):
                continue

            if "faithfulness" in col:
                if not chunks or not answer:
                    df.at[idx, col] = 0.0
                    continue
                sentences = [s.strip() for s in answer.replace(".", ".\n").split("\n") if s.strip()]
                if not sentences:
                    df.at[idx, col] = 0.0
                    continue
                ctx_emb = model.encode([" ".join(chunks)])[0]
                sent_embs = model.encode(sentences)
                sims = [cosine(s, ctx_emb) for s in sent_embs]
                df.at[idx, col] = round(float(np.mean(sims)), 4)

            elif "context" in col:
                if not chunks or not question:
                    df.at[idx, col] = 0.0
                    continue
                q_emb = model.encode([question])[0]
                c_embs = model.encode(chunks)
                sims = [cosine(q_emb, c) for c in c_embs]
                df.at[idx, col] = round(float(np.mean(sims)), 4)

    return df


# ---------------------------------------------------------------------------
# Summary helpers
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Baseline-only evaluation (AnswerRelevancy only — no context metrics)
# ---------------------------------------------------------------------------

def get_baseline_metrics_v2():
    """AnswerRelevancy only — context precision/faithfulness need retrieved context."""
    from ragas.metrics import AnswerRelevancy
    return [AnswerRelevancy()]


def get_baseline_metrics_v1():
    from ragas.metrics import answer_relevancy
    return [answer_relevancy]


def _build_baseline_dataset_v2(baseline_results: List[Dict]):
    """Build a ragas v0.2 EvaluationDataset for baseline (no real context)."""
    from ragas import EvaluationDataset
    from ragas.dataset_schema import SingleTurnSample

    samples = [
        SingleTurnSample(
            user_input=r["question"],
            response=r["answer"],
            retrieved_contexts=[""],
        )
        for r in baseline_results
    ]
    return EvaluationDataset(samples=samples)


def _evaluate_baseline_v1(baseline_results: List[Dict], llm_judge=None) -> "pd.DataFrame":
    """RAGAS v0.1.x baseline path — answer_relevancy only."""
    import pandas as pd
    from ragas import evaluate
    from datasets import Dataset

    data = {
        "question": [r["question"] for r in baseline_results],
        "answer":   [r["answer"]   for r in baseline_results],
        "contexts": [[""]          for _  in baseline_results],
    }
    dataset = Dataset.from_dict(data)
    metrics = get_baseline_metrics_v1()

    kwargs = {"dataset": dataset, "metrics": metrics}
    if llm_judge is not None:
        try:
            kwargs["llm"] = llm_judge
        except Exception:
            pass

    result = evaluate(**kwargs)
    try:
        df = result.to_pandas()
    except Exception:
        df = pd.DataFrame(result)

    if "question" not in df.columns:
        df.insert(0, "question", [r["question"] for r in baseline_results])
    return df


def _evaluate_baseline_v2(
    baseline_results: List[Dict], llm_judge=None, emb_judge=None
) -> "pd.DataFrame":
    """RAGAS v0.2.x baseline path — AnswerRelevancy only."""
    import pandas as pd
    from ragas import evaluate
    from ragas.run_config import RunConfig

    dataset = _build_baseline_dataset_v2(baseline_results)
    metrics = get_baseline_metrics_v2()

    if llm_judge is not None:
        for m in metrics:
            try:
                m.llm = llm_judge
                if emb_judge is not None and hasattr(m, "embeddings"):
                    m.embeddings = emb_judge
            except Exception:
                pass

    run_cfg = RunConfig(timeout=300, max_retries=3, max_wait=120)
    result = evaluate(dataset=dataset, metrics=metrics, run_config=run_cfg,
                      allow_nest_asyncio=True)

    try:
        df = result.to_pandas()
    except Exception:
        df = pd.DataFrame(result)

    if "question" not in df.columns and "user_input" in df.columns:
        df = df.rename(columns={"user_input": "question"})
    if "question" not in df.columns:
        df.insert(0, "question", [r["question"] for r in baseline_results])

    return df


def run_baseline_evaluation(
    baseline_results: List[Dict],
    model: str = "llama3.2:3b",
) -> "pd.DataFrame":
    """
    Evaluate baseline (no-RAG) results using AnswerRelevancy only.

    Faithfulness and context precision require retrieved context and are
    intentionally skipped for the baseline to avoid meaningless scores.

    Parameters
    ----------
    baseline_results : list of dicts with keys: question, answer
    model            : Ollama model name to use as LLM judge

    Returns
    -------
    pandas DataFrame with columns: question, answer_relevancy
    """
    import pandas as pd

    version = detect_ragas_version()
    logger.info("Baseline evaluation — ragas %s, metric: AnswerRelevancy only.", version)

    llm_judge, emb_judge = configure_ragas_llm(model, version)

    if version == "v2":
        df = _evaluate_baseline_v2(baseline_results, llm_judge, emb_judge)
    else:
        df = _evaluate_baseline_v1(baseline_results, llm_judge)

    return df


def summarise_results(df: "pd.DataFrame") -> Dict:
    """Compute per-metric averages from a RAGAS result DataFrame."""
    metric_cols = [
        c for c in df.columns
        if c not in ("question", "answer", "contexts", "user_input", "response", "retrieved_contexts")
        and df[c].dtype in ("float64", "float32", "int64")
    ]
    summary = {}
    for col in metric_cols:
        summary[col] = {
            "mean": round(float(df[col].mean()), 4),
            "std": round(float(df[col].std()), 4),
            "min": round(float(df[col].min()), 4),
            "max": round(float(df[col].max()), 4),
        }
    return summary


def compare_rag_vs_baseline(
    rag_df: "pd.DataFrame",
    baseline_df: "pd.DataFrame",
) -> "pd.DataFrame":
    """
    Build a side-by-side comparison DataFrame.
    Metric columns from rag_df and baseline_df are prefixed with rag_ and baseline_.
    """
    import pandas as pd

    metric_cols = [
        c for c in rag_df.columns
        if c not in ("question", "answer", "contexts", "user_input", "response", "retrieved_contexts")
        and rag_df[c].dtype in ("float64", "float32", "int64")
    ]

    rag_metrics = rag_df[metric_cols].add_prefix("rag_")
    baseline_metrics = baseline_df[[c for c in metric_cols if c in baseline_df.columns]].add_prefix("baseline_")

    combined = pd.concat([
        rag_df[["question"]].reset_index(drop=True),
        rag_metrics.reset_index(drop=True),
        baseline_metrics.reset_index(drop=True),
    ], axis=1)

    return combined
