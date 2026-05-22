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
    """Return ragas v0.2 metric objects."""
    from ragas.metrics import Faithfulness, AnswerRelevancy

    metrics = [Faithfulness(), AnswerRelevancy()]

    try:
        from ragas.metrics import ContextRelevancy
        metrics.append(ContextRelevancy())
    except ImportError:
        try:
            from ragas.metrics import ContextPrecision
            metrics.append(ContextPrecision())
        except ImportError:
            logger.warning("No context relevancy metric available.")

    return metrics


# ---------------------------------------------------------------------------
# LLM configuration for RAGAS
# ---------------------------------------------------------------------------

def configure_ragas_llm(model: str = "llama3.2:3b", ragas_version: str = "v1"):
    """
    Configure RAGAS to use a local Ollama model as its LLM judge.
    Works around the default OpenAI dependency.
    """
    try:
        from langchain_community.llms import Ollama as LCOllama
        from langchain_community.chat_models import ChatOllama

        lc_llm = LCOllama(model=model, temperature=0.0)
        chat_llm = ChatOllama(model=model, temperature=0.0)

        if ragas_version == "v2":
            try:
                from ragas.llms import LangchainLLMWrapper
                from ragas.embeddings import LangchainEmbeddingsWrapper
                from langchain_huggingface import HuggingFaceEmbeddings

                wrapped_llm = LangchainLLMWrapper(chat_llm)
                embeddings = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")
                wrapped_emb = LangchainEmbeddingsWrapper(embeddings)
                return wrapped_llm, wrapped_emb
            except ImportError as e:
                logger.warning("Could not configure v2 RAGAS LLM wrapper: %s", e)
                return chat_llm, None
        else:
            # v1 uses ragas.llms.LangchainLLM
            try:
                from ragas.llms import LangchainLLM
                return LangchainLLM(lc_llm), None
            except ImportError:
                return lc_llm, None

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
        return _evaluate_v2(rag_results, llm_judge, emb_judge)
    else:
        return _evaluate_v1(rag_results, llm_judge)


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

    logger.info("Running RAGAS v2 evaluation with %d metrics…", len(metrics))
    result = evaluate(dataset=dataset, metrics=metrics)

    try:
        df = result.to_pandas()
    except Exception:
        df = pd.DataFrame(result)

    if "question" not in df.columns and "user_input" in df.columns:
        df = df.rename(columns={"user_input": "question"})

    if "question" not in df.columns:
        df.insert(0, "question", [r["question"] for r in rag_results])

    return df


# ---------------------------------------------------------------------------
# Summary helpers
# ---------------------------------------------------------------------------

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
