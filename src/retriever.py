"""
retriever.py
------------
ChromaDB vector store interface for the RAG system.

Provides:
  - ChromaRetriever: wrapper around a persistent ChromaDB collection
  - Functions to index chunks and retrieve top-k relevant chunks for a query
"""

import logging
from pathlib import Path
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)

COLLECTION_NAME = "cybersecurity_ir"


class ChromaRetriever:
    """
    Wraps a ChromaDB PersistentClient collection.

    Usage:
        retriever = ChromaRetriever("./data/chroma_db")
        retriever.index(chunks, embeddings)
        results = retriever.retrieve("ransomware containment steps", top_k=3)
    """

    def __init__(self, persist_dir: str, collection_name: str = COLLECTION_NAME):
        import chromadb

        self.persist_dir = str(Path(persist_dir).resolve())
        self.collection_name = collection_name

        self.client = chromadb.PersistentClient(path=self.persist_dir)
        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        logger.info(
            "ChromaDB collection '%s' opened. Documents: %d",
            self.collection_name,
            self.collection.count(),
        )

    # ------------------------------------------------------------------
    # Indexing
    # ------------------------------------------------------------------

    def index(
        self,
        chunks: List[Dict],
        embeddings: List[List[float]],
        batch_size: int = 500,
    ) -> None:
        """Add chunks and their embeddings to the collection."""
        from tqdm import tqdm

        assert len(chunks) == len(embeddings), "chunks and embeddings must have equal length"

        # Determine what's already indexed
        existing_ids: set = set()
        try:
            existing = self.collection.get(include=[])
            existing_ids = set(existing.get("ids", []))
        except Exception:
            pass

        ids, docs, metas, embs = [], [], [], []

        for chunk, emb in zip(chunks, embeddings):
            # doc_id = chunk.get("chunk_id", "")
            doc_id = chunk.get("chunk_id") or chunk.get("id", "")
            if not doc_id:
                import hashlib
                doc_id = hashlib.md5(chunk["text"][:100].encode()).hexdigest()[:12]

            if doc_id in existing_ids:
                continue  # skip already-indexed chunk

            ids.append(doc_id)
            docs.append(chunk["text"])
            metas.append({
                "source": str(chunk.get("source", "")),
                "url": str(chunk.get("url", "")),
                "date": str(chunk.get("date", "")),
                "section": str(chunk.get("section", "")),
                "chunk_index": int(chunk.get("chunk_index", 0)),
            })
            embs.append(emb)

        if not ids:
            logger.info("All chunks already indexed. Nothing to add.")
            return

        logger.info("Indexing %d new chunks…", len(ids))
        for i in tqdm(range(0, len(ids), batch_size), desc="Indexing batches"):
            self.collection.add(
                ids=ids[i : i + batch_size],
                documents=docs[i : i + batch_size],
                metadatas=metas[i : i + batch_size],
                embeddings=embs[i : i + batch_size],
            )

        logger.info(
            "Indexing complete. Total documents in collection: %d",
            self.collection.count(),
        )

    # ------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------

    def retrieve(
        self,
        query: str,
        top_k: int = 3,
        embedder=None,
    ) -> List[Dict]:
        """
        Retrieve the top_k most relevant chunks for `query`.

        Parameters
        ----------
        query   : natural-language question
        top_k   : number of chunks to return
        embedder: SentenceTransformer model (required if collection uses
                  raw embeddings rather than a built-in embedding function)

        Returns list of dicts with keys: text, source, url, date, section, score
        """
        if embedder is None:
            raise ValueError("embedder must be provided for retrieval")

        query_vec = embedder.encode([query], show_progress_bar=False).tolist()

        results = self.collection.query(
            query_embeddings=query_vec,
            n_results=min(top_k, self.collection.count()),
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
                "source": meta.get("source", ""),
                "url": meta.get("url", ""),
                "date": meta.get("date", ""),
                "section": meta.get("section", ""),
                "score": round(1 - dist, 4),  # cosine similarity
            })

        return chunks

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------

    def stats(self) -> Dict:
        """Return collection statistics."""
        count = self.collection.count()
        stats = {
            "collection_name": self.collection_name,
            "document_count": count,
            "persist_dir": self.persist_dir,
        }

        # Sample one document to get embedding dimension
        if count > 0:
            try:
                sample = self.collection.get(
                    limit=1, include=["embeddings"]
                )
                if sample.get("embeddings") and sample["embeddings"]:
                    stats["embedding_dim"] = len(sample["embeddings"][0])
            except Exception:
                stats["embedding_dim"] = "unknown"

        return stats

    def delete_collection(self) -> None:
        """Drop and recreate the collection (for re-indexing from scratch)."""
        self.client.delete_collection(self.collection_name)
        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        logger.info("Collection '%s' reset.", self.collection_name)
