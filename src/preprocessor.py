"""
preprocessor.py
---------------
Text cleaning, chunking, deduplication, and embedding utilities.

Pipeline:
  raw records -> clean_text() -> chunk_records() -> deduplicate() -> embed()
"""

import re
import json
import hashlib
import logging
from pathlib import Path
from typing import List, Dict, Tuple

from tqdm import tqdm

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Text cleaning
# ---------------------------------------------------------------------------

_HTML_TAG = re.compile(r"<[^>]+>")
_WHITESPACE = re.compile(r"\s+")
_PAGE_NUMBER = re.compile(r"(?m)^\s*\d+\s*$")
_HEADER_FOOTER = re.compile(
    r"(?i)(page \d+ of \d+|nist special publication|draft|public draft|"
    r"computer security|information technology laboratory|"
    r"national institute of standards and technology)"
)
_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")   # [text](url) → text
_MD_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]+\)")    # ![alt](url) → ""
_MD_HEADER = re.compile(r"(?m)^#{1,6}\s+")         # ## Heading → ""
_MD_BOLD_ITALIC = re.compile(r"\*{1,3}([^*]+)\*{1,3}")  # **text** → text
_MD_CODE_BLOCK = re.compile(r"```[\s\S]*?```")      # fenced code blocks → ""
_MD_INLINE_CODE = re.compile(r"`([^`]+)`")          # `code` → code
_MD_HR = re.compile(r"(?m)^[-*_]{3,}\s*$")         # --- / *** → ""


def clean_text(text: str) -> str:
    """Strip HTML, normalise whitespace, remove page numbers and boilerplate."""
    if not text:
        return ""
    # Remove HTML tags
    text = _HTML_TAG.sub(" ", text)
    # Remove page numbers on their own line
    text = _PAGE_NUMBER.sub("", text)
    # Collapse whitespace
    text = _WHITESPACE.sub(" ", text).strip()
    return text


def strip_markdown(text: str) -> str:
    """Remove Markdown formatting, keeping plain prose. Used for MITRE ATT&CK chunks."""
    if not text:
        return ""
    text = _MD_IMAGE.sub("", text)
    text = _MD_LINK.sub(r"\1", text)        # keep link text, drop URL
    text = _MD_CODE_BLOCK.sub("", text)
    text = _MD_INLINE_CODE.sub(r"\1", text)
    text = _MD_HEADER.sub("", text)
    text = _MD_BOLD_ITALIC.sub(r"\1", text)
    text = _MD_HR.sub("", text)
    text = _WHITESPACE.sub(" ", text).strip()
    return text


def clean_record(record: Dict) -> Dict:
    """Apply clean_text to the 'text' field of a record."""
    return {**record, "text": clean_text(record.get("text", ""))}


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------

def chunk_text(
    text: str,
    chunk_size: int = 800,
    chunk_overlap: int = 100,
) -> List[str]:
    """
    RecursiveCharacterTextSplitter-style chunking.
    Tries to split on paragraphs -> newlines -> sentences -> words.
    """
    if len(text) <= chunk_size:
        return [text] if text.strip() else []

    separators = ["\n\n", "\n", ". ", " ", ""]
    return _recursive_split(text, separators, chunk_size, chunk_overlap)


def _recursive_split(
    text: str, separators: List[str], chunk_size: int, chunk_overlap: int
) -> List[str]:
    if not text.strip():
        return []

    sep = separators[0] if separators else ""
    remaining_seps = separators[1:]

    if sep == "" or len(text) <= chunk_size:
        # Base case: split by character count
        chunks = []
        start = 0
        while start < len(text):
            end = start + chunk_size
            chunks.append(text[start:end])
            start = end - chunk_overlap
        return [c for c in chunks if c.strip()]

    parts = text.split(sep)
    chunks: List[str] = []
    current = ""

    for part in parts:
        candidate = (current + sep + part).strip() if current else part.strip()
        if len(candidate) <= chunk_size:
            current = candidate
        else:
            if current:
                chunks.append(current)
            if len(part) > chunk_size and remaining_seps:
                # Recurse on the oversized part
                chunks.extend(_recursive_split(part, remaining_seps, chunk_size, chunk_overlap))
                current = ""
            else:
                current = part

    if current.strip():
        chunks.append(current)

    # Apply overlap: prepend tail of previous chunk
    if chunk_overlap > 0 and len(chunks) > 1:
        overlapped = [chunks[0]]
        for i in range(1, len(chunks)):
            tail = chunks[i - 1][-chunk_overlap:]
            overlapped.append((tail + " " + chunks[i]).strip())
        chunks = overlapped

    return [c for c in chunks if len(c.strip()) >= 30]


def chunk_records(
    records: List[Dict],
    chunk_size: int = 800,
    chunk_overlap: int = 100,
) -> List[Dict]:
    """Split each record's text into chunks, preserving metadata."""
    chunked: List[Dict] = []
    for record in tqdm(records, desc="Chunking records"):
        text = record.get("text", "").strip()
        if not text:
            continue
        if record.get("source", "") == "MITRE ATT&CK":
            text = strip_markdown(text)
        chunks = chunk_text(text, chunk_size, chunk_overlap)
        for idx, chunk in enumerate(chunks):
            if len(chunk.strip()) < 30:
                continue
            chunked.append({
                **record,
                "text": chunk,
                "chunk_index": idx,
                "chunk_id": _chunk_id(record, idx),
            })
    logger.info("Produced %d chunks from %d records.", len(chunked), len(records))
    return chunked


def _chunk_id(record: Dict, idx: int) -> str:
    text_sample = record.get("text", "")[:80]
    key = f"{record.get('source', '')}|{record.get('url', '')}|{record.get('section', '')}|{idx}|{text_sample}"
    return hashlib.md5(key.encode()).hexdigest()[:12]


# ---------------------------------------------------------------------------
# Deduplication
# ---------------------------------------------------------------------------

def _text_fingerprint(text: str) -> str:
    """Normalised fingerprint for near-duplicate detection."""
    normalised = re.sub(r"\W+", "", text.lower())
    return hashlib.md5(normalised[:300].encode()).hexdigest()


def balance_sources(
    chunks: List[Dict],
    mitre_source: str = "MITRE ATT&CK",
    max_mitre_fraction: float = 0.30,
    random_seed: int = 42,
) -> List[Dict]:
    """
    Cap MITRE ATT&CK chunks to at most max_mitre_fraction of the total.
    Randomly samples from MITRE to reach the cap; all other sources are kept intact.
    """
    import random
    random.seed(random_seed)

    mitre = [c for c in chunks if c.get("source", "") == mitre_source]
    others = [c for c in chunks if c.get("source", "") != mitre_source]

    if not mitre:
        logger.info("balance_sources: no MITRE ATT&CK chunks found, returning unchanged.")
        return chunks

    # max_mitre / (others + max_mitre) == max_mitre_fraction
    # => max_mitre = others * fraction / (1 - fraction)
    max_mitre = max(1, int(len(others) * max_mitre_fraction / (1.0 - max_mitre_fraction)))

    if len(mitre) > max_mitre:
        sampled = random.sample(mitre, max_mitre)
        logger.info(
            "balance_sources: MITRE ATT&CK %d → %d chunks (%.0f%% of %d total).",
            len(mitre), max_mitre,
            100.0 * max_mitre / (len(others) + max_mitre),
            len(others) + max_mitre,
        )
    else:
        sampled = mitre
        logger.info(
            "balance_sources: MITRE ATT&CK already within limit (%d / %d).",
            len(mitre), max_mitre,
        )

    balanced = others + sampled
    random.shuffle(balanced)
    logger.info("balance_sources: %d total chunks after balancing.", len(balanced))
    return balanced


def deduplicate(chunks: List[Dict], similarity_threshold: int = 200) -> List[Dict]:
    """
    Remove near-duplicate chunks.
    Two chunks are considered duplicates if their first `similarity_threshold`
    normalised characters are identical (same fingerprint).
    """
    seen: set = set()
    unique: List[Dict] = []
    for chunk in chunks:
        fp = _text_fingerprint(chunk["text"])
        if fp not in seen:
            seen.add(fp)
            unique.append(chunk)
    logger.info("Deduplication: %d -> %d chunks.", len(chunks), len(unique))
    return unique


# ---------------------------------------------------------------------------
# Embedding (sentence-transformers)
# ---------------------------------------------------------------------------

def load_embedder(model_name: str = "multi-qa-mpnet-base-cos-v1"):
    """Load and return a SentenceTransformer model."""
    from sentence_transformers import SentenceTransformer
    logger.info("Loading embedding model: %s", model_name)
    model = SentenceTransformer(model_name)
    return model


def embed_chunks(
    chunks: List[Dict],
    model,
    batch_size: int = 64,
) -> Tuple[List[Dict], List[List[float]]]:
    """
    Embed all chunks using the provided SentenceTransformer model.
    Returns (chunks, embeddings) where embeddings[i] corresponds to chunks[i].
    """
    texts = [c["text"] for c in chunks]
    logger.info("Embedding %d chunks (batch_size=%d)…", len(texts), batch_size)

    embeddings = []
    for i in tqdm(range(0, len(texts), batch_size), desc="Embedding batches"):
        batch = texts[i : i + batch_size]
        vecs = model.encode(batch, show_progress_bar=False).tolist()
        embeddings.extend(vecs)

    logger.info("Embedding complete. Dimension: %d", len(embeddings[0]) if embeddings else 0)
    return chunks, embeddings


# ---------------------------------------------------------------------------
# Persistence helpers
# ---------------------------------------------------------------------------

def save_chunks(chunks: List[Dict], path: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False, indent=2)
    logger.info("Saved %d chunks to %s", len(chunks), path)


def load_chunks(path: str) -> List[Dict]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
