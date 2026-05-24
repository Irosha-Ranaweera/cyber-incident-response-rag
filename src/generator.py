"""
generator.py
------------
Ollama LLM interface for the RAG system.

Provides:
  - OllamaGenerator: thin wrapper around the `ollama` Python library
  - RAGChain: combines retriever + generator into a pipeline
  - Prompt templates for RAG and baseline (no-RAG) modes
"""

import logging
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompt templates
# ---------------------------------------------------------------------------

RAG_PROMPT_TEMPLATE = """\
You are a cybersecurity incident response expert. Answer the question using ONLY \
the numbered context passages below.

RULES:
1. Base every statement on the context passages. Prefer exact wording; paraphrase \
only when needed for clarity.
2. Cite each claim immediately with [Source N].
3. Do NOT add background knowledge not present in the passages.
4. Answer ONLY the specific question asked — do not expand into general related topics.
5. Give exactly 2-3 concise bullet points. Extract and use the parts of the context \
that DO apply. Do NOT write bullets about what the context lacks.
6. Each bullet MUST use the same key terms from the question (e.g., if the question \
asks about "reinfection", use that word; if it asks about "metrics", name specific metrics).
7. Do NOT open with "Here are...", "Based on the context...", or any similar preamble. \
Start directly with the first bullet point.

Context:
{context}

Question: {question}

If the question contains multiple parts (e.g., "A and B"), ensure at least one bullet \
directly addresses each part.
Answer (grounded in context, with [Source N] citations):"""

BASELINE_PROMPT_TEMPLATE = """\
You are a cybersecurity expert helping practitioners with incident response.
Answer the following question with 3 concise, actionable guidelines.

Question: {question}"""


def format_rag_prompt(question: str, context_chunks: List[Dict]) -> str:
    """Build the RAG prompt by concatenating retrieved chunk texts."""
    context_texts = []
    for i, chunk in enumerate(context_chunks, 1):
        source_label = chunk.get("source", "Unknown")
        section = chunk.get("section", "")
        header = f"[Source {i}: {source_label}" + (f" — {section}" if section else "") + "]"
        context_texts.append(f"{header}\n{chunk['text']}")
    context = "\n\n---\n\n".join(context_texts)
    return RAG_PROMPT_TEMPLATE.format(context=context, question=question)


def format_baseline_prompt(question: str) -> str:
    return BASELINE_PROMPT_TEMPLATE.format(question=question)


# ---------------------------------------------------------------------------
# Ollama generator
# ---------------------------------------------------------------------------

class OllamaGenerator:
    """
    Wrapper around the `ollama` Python library for text generation.

    Raises a RuntimeError with a helpful message if Ollama is not running.
    """

    def __init__(
        self,
        model: str = "llama3.2:3b",
        temperature: float = 0.0,
        max_tokens: int = 512,
    ):
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._client = None

    def _get_client(self):
        if self._client is None:
            try:
                import ollama
                self._client = ollama
            except ImportError as e:
                raise ImportError(
                    "The `ollama` package is not installed. "
                    "Run: pip install ollama"
                ) from e
        return self._client

    def check_connection(self) -> bool:
        """Return True if Ollama is reachable, False otherwise."""
        try:
            client = self._get_client()
            client.list()
            return True
        except Exception:
            return False

    def generate(self, prompt: str) -> str:
        """
        Generate a response for the given prompt.
        Returns the model's text response.
        """
        client = self._get_client()
        try:
            response = client.chat(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                options={
                    "temperature": self.temperature,
                    "num_predict": self.max_tokens,
                },
            )
            return response["message"]["content"].strip()
        except Exception as exc:
            err_str = str(exc).lower()
            if "connection refused" in err_str or "connect" in err_str:
                raise RuntimeError(
                    "\n\nOllama is not running or not reachable.\n"
                    "Please start Ollama:\n"
                    "  macOS/Linux: run `ollama serve` in a terminal\n"
                    "  Windows:     start the Ollama application\n"
                    f"\nOriginal error: {exc}"
                )
            if "model" in err_str and "not found" in err_str:
                raise RuntimeError(
                    f"\n\nModel '{self.model}' not found in Ollama.\n"
                    f"Pull it with: ollama pull {self.model}\n"
                    f"\nOriginal error: {exc}"
                )
            raise


# ---------------------------------------------------------------------------
# LangChain-compatible Ollama wrapper (for RAGAS integration)
# ---------------------------------------------------------------------------

def get_langchain_ollama(model: str = "llama3.2:3b"):
    """
    Return a LangChain LLM object backed by local Ollama.
    Used by RAGAS for LLM-as-judge evaluation.
    """
    try:
        from langchain_community.llms import Ollama as LCOllama
        return LCOllama(model=model, temperature=0.0)
    except ImportError:
        try:
            from langchain.llms import Ollama as LCOllama
            return LCOllama(model=model, temperature=0.0)
        except ImportError as e:
            raise ImportError(
                "langchain-community is not installed. "
                "Run: pip install langchain-community"
            ) from e


# ---------------------------------------------------------------------------
# RAG chain
# ---------------------------------------------------------------------------

class RAGChain:
    """
    Combines a ChromaRetriever, an embedder, and an OllamaGenerator
    into a single pipeline.

    Usage:
        chain = RAGChain(retriever, embedder, generator)
        result = chain.run("How do I contain a ransomware infection?")
    """

    def __init__(self, retriever, embedder, generator: OllamaGenerator, top_k: int = 3):
        self.retriever = retriever
        self.embedder = embedder
        self.generator = generator
        self.top_k = top_k

    def run(self, question: str) -> Dict:
        """
        Full RAG pipeline: retrieve -> rerank -> prompt -> generate.

        Retrieves top_k chunks by vector similarity, then reorders them by
        source authority priority (NIST/CISA first, MITRE last) before
        building the prompt.  top_k is unchanged.

        Returns a dict with:
          question, context_chunks, prompt, answer
        """
        from retriever import rerank_by_source_priority

        context_chunks = self.retriever.retrieve(
            question, top_k=self.top_k, embedder=self.embedder
        )
        context_chunks = rerank_by_source_priority(context_chunks)

        prompt = format_rag_prompt(question, context_chunks)
        answer = self.generator.generate(prompt)
        return {
            "question": question,
            "context_chunks": context_chunks,
            "prompt": prompt,
            "answer": answer,
        }

    def run_baseline(self, question: str) -> Dict:
        """
        Baseline (no-RAG) pipeline: prompt only, no retrieval.

        Returns a dict with: question, prompt, answer
        """
        prompt = format_baseline_prompt(question)
        answer = self.generator.generate(prompt)
        return {
            "question": question,
            "prompt": prompt,
            "answer": answer,
        }
