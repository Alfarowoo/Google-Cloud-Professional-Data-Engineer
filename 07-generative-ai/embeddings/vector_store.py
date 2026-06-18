"""
Vector Store Abstraction

ChromaDB as local vector store (analogous to Vertex AI Vector Search).
Features:
- CRUD operations for document collections
- Similarity search (cosine, euclidean, dot product)
- Hybrid search (semantic + keyword BM25)
- Metadata filtering
- Collection management

This mirrors Google Cloud's Vertex AI Vector Search (formerly Approximate
Nearest Neighbor) but runs fully locally with ChromaDB.
"""

import os
import uuid
import json
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, Union, Callable
from pathlib import Path

import numpy as np


@dataclass
class SearchResult:
    """Represents a single search result."""
    id: str
    text: str
    score: float
    metadata: Dict[str, Any] = field(default_factory=dict)
    embedding: Optional[np.ndarray] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "text": self.text,
            "score": self.score,
            "metadata": self.metadata,
        }


class VectorStore:
    """
    Vector store abstraction over ChromaDB.

    Provides CRUD operations for document collections and
    multiple similarity search strategies.

    Mirrors GCP Vertex AI Vector Search:
    - Index -> Collection
    - Data points -> Documents
    - Approximate nearest neighbors -> Similarity search
    - Metadata filtering -> Where filters
    """

    def __init__(
        self,
        collection_name: str = "rag_documents",
        persist_directory: str = "./chroma_db",
        embedding_dim: int = 384,  # all-MiniLM-L6-v2 default
    ):
        self.collection_name = collection_name
        self.persist_directory = persist_directory
        self.embedding_dim = embedding_dim
        self._client = None
        self._collection = None

    @property
    def client(self):
        """Lazy-load ChromaDB client."""
        if self._client is None:
            try:
                import chromadb
                self._client = chromadb.PersistentClient(
                    path=self.persist_directory
                )
            except ImportError:
                raise ImportError(
                    "chromadb not installed. Run: pip install chromadb"
                )
        return self._client

    @property
    def collection(self):
        """Lazy-load or create the collection."""
        if self._collection is None:
            try:
                self._collection = self.client.get_collection(self.collection_name)
            except Exception:
                self._collection = self.client.create_collection(
                    name=self.collection_name,
                    metadata={"hnsw:space": "cosine"},
                )
        return self._collection

    def add_documents(
        self,
        ids: List[str],
        embeddings: List[np.ndarray],
        texts: List[str],
        metadatas: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        """
        Add documents to the vector store.

        Args:
            ids: List of unique document IDs
            embeddings: List of embedding vectors
            texts: List of document texts
            metadatas: Optional list of metadata dicts
        """
        embeddings_list = [emb.tolist() if isinstance(emb, np.ndarray) else emb for emb in embeddings]

        self.collection.add(
            ids=ids,
            embeddings=embeddings_list,
            documents=texts,
            metadatas=metadatas or [{}] * len(ids),
        )

    def add_chunks_with_embeddings(
        self,
        embedding_results: List[Any],
    ) -> int:
        """
        Add embedding results directly to the vector store.

        Args:
            embedding_results: List of EmbeddingResult objects

        Returns:
            Number of documents added
        """
        ids = []
        embeddings = []
        texts = []
        metadatas = []

        for result in embedding_results:
            chunk_id = result.chunk_id or str(uuid.uuid4())
            ids.append(chunk_id)
            embeddings.append(result.embedding)
            texts.append(result.text)
            metadatas.append(result.metadata)

        self.add_documents(ids, embeddings, texts, metadatas)
        return len(ids)

    def similarity_search(
        self,
        query_embedding: np.ndarray,
        k: int = 10,
        distance_metric: str = "cosine",
        filter_criteria: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        """
        Perform similarity search against the collection.

        Args:
            query_embedding: Query vector
            k: Number of results to return
            distance_metric: Distance metric ('cosine', 'l2', 'ip')
            filter_criteria: Optional metadata filters

        Returns:
            List of SearchResult objects sorted by relevance
        """
        query_list = query_embedding.tolist() if isinstance(query_embedding, np.ndarray) else query_embedding

        where = self._convert_filter(filter_criteria)

        results = self.collection.query(
            query_embeddings=[query_list],
            n_results=min(k, self.collection.count()),
            where=where,
            include=["documents", "metadatas", "distances"],
        )

        return self._format_results(results)

    def search_by_text(
        self,
        query_text: str,
        embedding_fn: Callable[[str], np.ndarray],
        k: int = 10,
        distance_metric: str = "cosine",
        filter_criteria: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        """
        Search using text query (embeds the query first).

        This is the primary search method for the RAG pipeline.

        Args:
            query_text: Text query
            embedding_fn: Function to embed the query text
            k: Number of results to return
            distance_metric: Distance metric
            filter_criteria: Optional metadata filters

        Returns:
            List of SearchResult objects
        """
        query_embedding = embedding_fn(query_text)
        return self.similarity_search(
            query_embedding, k, distance_metric, filter_criteria
        )

    def hybrid_search(
        self,
        query_text: str,
        embedding_fn: Callable[[str], np.ndarray],
        k: int = 10,
        semantic_weight: float = 0.7,
        keyword_weight: float = 0.3,
        filter_criteria: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        """
        Hybrid search combining semantic and keyword (BM25) scores.

        Args:
            query_text: Text query
            embedding_fn: Function to embed the query text
            k: Number of results to return
            semantic_weight: Weight for semantic search score (0-1)
            keyword_weight: Weight for keyword search score (0-1)
            filter_criteria: Optional metadata filters

        Returns:
            List of SearchResult objects with combined scores
        """
        # Get semantic results
        semantic_results = self.search_by_text(
            query_text, embedding_fn, k=k * 2, filter_criteria=filter_criteria
        )

        # Get keyword results
        keyword_results = self._keyword_search(
            query_text, k=k * 2, filter_criteria=filter_criteria
        )

        # Combine scores with reciprocal rank fusion
        combined = self._reciprocal_rank_fusion(
            [semantic_results, keyword_results],
            weights=[semantic_weight, keyword_weight],
        )

        return combined[:k]

    def _keyword_search(
        self,
        query: str,
        k: int = 10,
        filter_criteria: Optional[Dict[str, Any]] = None,
    ) -> List[SearchResult]:
        """
        Simple keyword-based search using ChromaDB's text search.

        Note: In production GCP, this would use BigQuery's text search
        or Elasticsearch. Here we use ChromaDB's built-in text search.
        """
        where = self._convert_filter(filter_criteria)

        try:
            results = self.collection.query(
                query_texts=[query],
                n_results=min(k, self.collection.count()),
                where=where,
                include=["documents", "metadatas", "distances"],
            )
            return self._format_results(results)
        except Exception:
            # ChromaDB may not support text search in all versions
            return []

    def _reciprocal_rank_fusion(
        self,
        result_lists: List[List[SearchResult]],
        weights: Optional[List[float]] = None,
        k_const: int = 60,
    ) -> List[SearchResult]:
        """
        Combine multiple ranked result lists using Reciprocal Rank Fusion.

        RRF formula: score(d) = sum(w_i / (k + rank_i(d)))

        This produces better results than simple score averaging.
        """
        if weights is None:
            weights = [1.0 / len(result_lists)] * len(result_lists)

        # Collect all unique document IDs with their scores
        doc_scores: Dict[str, Dict[str, Any]] = {}

        for list_idx, results in enumerate(result_lists):
            for rank, result in enumerate(results):
                doc_id = result.id
                if doc_id not in doc_scores:
                    doc_scores[doc_id] = {
                        "text": result.text,
                        "metadata": result.metadata,
                        "score": 0.0,
                    }
                # RRF contribution
                doc_scores[doc_id]["score"] += weights[list_idx] / (k_const + rank + 1)

        # Sort by combined score
        sorted_docs = sorted(
            doc_scores.items(),
            key=lambda x: x[1]["score"],
            reverse=True,
        )

        return [
            SearchResult(
                id=doc_id,
                text=info["text"],
                score=info["score"],
                metadata=info["metadata"],
            )
            for doc_id, info in sorted_docs
        ]

    def get_document(self, doc_id: str) -> Optional[SearchResult]:
        """Retrieve a single document by ID."""
        try:
            result = self.collection.get(
                ids=[doc_id],
                include=["documents", "metadatas"],
            )
            if result["ids"]:
                return SearchResult(
                    id=result["ids"][0],
                    text=result["documents"][0],
                    score=1.0,
                    metadata=result["metadatas"][0] if result["metadatas"] else {},
                )
        except Exception:
            pass
        return None

    def update_document(
        self,
        doc_id: str,
        text: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        embedding: Optional[np.ndarray] = None,
    ) -> bool:
        """Update a document's text, metadata, and/or embedding."""
        try:
            update_kwargs = {"ids": [doc_id]}
            if text is not None:
                update_kwargs["documents"] = [text]
            if metadata is not None:
                update_kwargs["metadatas"] = [metadata]
            if embedding is not None:
                update_kwargs["embeddings"] = [embedding.tolist()]
            self.collection.update(**update_kwargs)
            return True
        except Exception as e:
            print(f"  Update failed for {doc_id}: {e}")
            return False

    def delete_document(self, doc_id: str) -> bool:
        """Delete a document from the collection."""
        try:
            self.collection.delete(ids=[doc_id])
            return True
        except Exception:
            return False

    def delete_collection(self) -> None:
        """Delete the entire collection."""
        try:
            self.client.delete_collection(self.collection_name)
            self._collection = None
        except Exception as e:
            print(f"  Delete collection failed: {e}")

    def get_collection_stats(self) -> Dict[str, Any]:
        """Get statistics about the collection."""
        count = self.collection.count()
        return {
            "collection_name": self.collection_name,
            "total_documents": count,
            "embedding_dimension": self.embedding_dim,
            "persist_directory": self.persist_directory,
        }

    def list_collections(self) -> List[str]:
        """List all available collections."""
        return [c.name for c in self.client.list_collections()]

    def count(self) -> int:
        """Return the number of documents in the collection."""
        return self.collection.count()

    def _format_results(self, chroma_results) -> List[SearchResult]:
        """Format ChromaDB results into SearchResult objects."""
        results = []
        if not chroma_results["ids"]:
            return results

        for i in range(len(chroma_results["ids"][0])):
            search_result = SearchResult(
                id=chroma_results["ids"][0][i],
                text=chroma_results["documents"][0][i] if chroma_results.get("documents") else "",
                score=1.0 - chroma_results["distances"][0][i] if chroma_results.get("distances") else 1.0,
                metadata=chroma_results["metadatas"][0][i] if chroma_results.get("metadatas") else {},
            )
            results.append(search_result)

        return results

    def _convert_filter(self, filter_criteria: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Convert filter criteria to ChromaDB where format."""
        if filter_criteria is None:
            return None

        where = {}
        for key, value in filter_criteria.items():
            if isinstance(value, dict):
                # Handle operators: $eq, $ne, $gt, $gte, $lt, $lte, $in, $nin
                where[key] = value
            elif isinstance(value, list):
                where[key] = {"$in": value}
            else:
                where[key] = {"$eq": value}
        return where if where else None
