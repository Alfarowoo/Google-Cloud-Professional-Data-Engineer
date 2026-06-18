"""
Embedding Pipeline

Generates embeddings for document chunks using Sentence Transformers.
Features:
- Sentence Transformers (all-MiniLM-L6-v2) for local embedding
- Batch processing for efficiency
- Embedding normalization
- Caching layer to avoid redundant computation

This mirrors Google Cloud's Vertex AI Embeddings API but runs
fully locally with open-source models.
"""

import os
import json
import hashlib
import pickle
import numpy as np
from pathlib import Path
from typing import List, Optional, Dict, Any, Union
from dataclasses import dataclass, field


@dataclass
class EmbeddingResult:
    """Represents a single embedding result."""
    text: str
    embedding: np.ndarray
    chunk_id: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "embedding_dim": len(self.embedding),
            "embedding": self.embedding.tolist(),
            "metadata": self.metadata,
        }


class EmbeddingCache:
    """Disk-based cache for embeddings to avoid recomputation."""

    def __init__(self, cache_dir: str = ".embedding_cache"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _hash_key(self, text: str, model_name: str) -> str:
        """Generate a cache key from text and model name."""
        raw = f"{model_name}:{text}"
        return hashlib.sha256(raw.encode()).hexdigest()

    def get(self, text: str, model_name: str) -> Optional[np.ndarray]:
        """Retrieve cached embedding if it exists."""
        key = self._hash_key(text, model_name)
        cache_file = self.cache_dir / f"{key}.npy"
        if cache_file.exists():
            return np.load(str(cache_file))
        return None

    def set(self, text: str, model_name: str, embedding: np.ndarray) -> None:
        """Cache an embedding to disk."""
        key = self._hash_key(text, model_name)
        cache_file = self.cache_dir / f"{key}.npy"
        np.save(str(cache_file), embedding)

    def clear(self) -> None:
        """Clear all cached embeddings."""
        for f in self.cache_dir.glob("*.npy"):
            f.unlink()

    def size(self) -> int:
        """Return number of cached embeddings."""
        return len(list(self.cache_dir.glob("*.npy")))


class EmbeddingPipeline:
    """
    Embedding generation pipeline.

    Uses Sentence Transformers to generate embeddings locally.
    Supports batch processing for efficiency and caching to avoid
    regenerating embeddings for the same text.

    Mirrors GCP Vertex AI Embeddings API:
    - text-embedding-004 -> Sentence Transformers
    - Batch prediction -> Batch processing
    - Online prediction -> Single text embedding
    """

    def __init__(
        self,
        model_name: str = "all-MiniLM-L6-v2",
        device: str = "cpu",
        batch_size: int = 32,
        normalize: bool = True,
        use_cache: bool = True,
        cache_dir: str = ".embedding_cache",
    ):
        self.model_name = model_name
        self.device = device
        self.batch_size = batch_size
        self.normalize = normalize
        self.use_cache = use_cache
        self._model = None
        self._cache = EmbeddingCache(cache_dir) if use_cache else None

    @property
    def model(self):
        """Lazy-load the Sentence Transformers model."""
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer(
                    self.model_name,
                    device=self.device,
                )
                print(f"  Loaded embedding model: {self.model_name}")
            except ImportError:
                raise ImportError(
                    "sentence-transformers not installed. "
                    "Run: pip install sentence-transformers"
                )
        return self._model

    @property
    def embedding_dim(self) -> int:
        """Return the embedding dimension of the loaded model."""
        return self.model.get_sentence_embedding_dimension()

    def embed_text(self, text: str) -> np.ndarray:
        """
        Generate embedding for a single text string.

        Mirrors Vertex AI's online prediction endpoint.
        """
        # Check cache first
        if self.use_cache and self._cache:
            cached = self._cache.get(text, self.model_name)
            if cached is not None:
                return cached

        # Generate embedding
        embedding = self.model.encode(text, normalize_embeddings=self.normalize)
        embedding = np.array(embedding, dtype=np.float32)

        # Cache it
        if self.use_cache and self._cache:
            self._cache.set(text, self.model_name, embedding)

        return embedding

    def embed_batch(
        self,
        texts: List[str],
        chunk_ids: Optional[List[str]] = None,
        metadata_list: Optional[List[Dict[str, Any]]] = None,
        show_progress: bool = False,
    ) -> List[EmbeddingResult]:
        """
        Generate embeddings for a batch of texts.

        Processes texts in mini-batches for efficiency.
        Mirrors Vertex AI's batch prediction.

        Args:
            texts: List of text strings to embed
            chunk_ids: Optional list of chunk IDs
            metadata_list: Optional list of metadata dicts
            show_progress: Whether to show a progress bar

        Returns:
            List of EmbeddingResult objects
        """
        results = []
        uncached_texts = []
        uncached_indices = []

        # Check cache for each text
        if self.use_cache and self._cache:
            for i, text in enumerate(texts):
                cached = self._cache.get(text, self.model_name)
                if cached is not None:
                    chunk_id = chunk_ids[i] if chunk_ids else None
                    meta = metadata_list[i] if metadata_list else {}
                    results.append(EmbeddingResult(
                        text=text,
                        embedding=cached,
                        chunk_id=chunk_id,
                        metadata=meta,
                    ))
                else:
                    uncached_texts.append(text)
                    uncached_indices.append(i)
        else:
            uncached_texts = texts
            uncached_indices = list(range(len(texts)))

        # Process uncached texts in batches
        if uncached_texts:
            num_batches = (len(uncached_texts) + self.batch_size - 1) // self.batch_size

            for batch_idx in range(num_batches):
                start = batch_idx * self.batch_size
                end = min(start + self.batch_size, len(uncached_texts))
                batch_texts = uncached_texts[start:end]

                if show_progress:
                    print(f"  Encoding batch {batch_idx + 1}/{num_batches} ({len(batch_texts)} texts)")

                # Generate embeddings for this batch
                batch_embeddings = self.model.encode(
                    batch_texts,
                    normalize_embeddings=self.normalize,
                    show_progress_bar=False,
                )

                # Ensure 2D array
                if len(batch_embeddings.shape) == 1:
                    batch_embeddings = batch_embeddings.reshape(1, -1)

                # Store results
                for i, embedding in enumerate(batch_embeddings):
                    global_idx = uncached_indices[start + i]
                    embedding = np.array(embedding, dtype=np.float32)

                    text = uncached_texts[start + i]
                    chunk_id = chunk_ids[global_idx] if chunk_ids else None
                    meta = metadata_list[global_idx] if metadata_list else {}

                    # Cache it
                    if self.use_cache and self._cache:
                        self._cache.set(text, self.model_name, embedding)

                    results.append(EmbeddingResult(
                        text=text,
                        embedding=embedding,
                        chunk_id=chunk_id,
                        metadata=meta,
                    ))

        # Sort results to maintain original order (if all were cached)
        if chunk_ids and len(results) == len(texts):
            id_to_result = {r.chunk_id: r for r in results if r.chunk_id}
            sorted_results = []
            for cid in chunk_ids:
                if cid in id_to_result:
                    sorted_results.append(id_to_result[cid])
            if len(sorted_results) == len(results):
                results = sorted_results

        return results

    def embed_chunks(
        self,
        chunks: List[Any],
        show_progress: bool = False,
    ) -> List[EmbeddingResult]:
        """
        Convenience method: embed a list of Chunk objects directly.

        Args:
            chunks: List of Chunk objects (from chunking_strategies)
            show_progress: Whether to show a progress bar

        Returns:
            List of EmbeddingResult objects
        """
        texts = [c.text for c in chunks]
        chunk_ids = [c.chunk_id for c in chunks]
        metadata_list = [c.metadata for c in chunks]

        return self.embed_batch(
            texts=texts,
            chunk_ids=chunk_ids,
            metadata_list=metadata_list,
            show_progress=show_progress,
        )

    def normalize_embedding(self, embedding: np.ndarray) -> np.ndarray:
        """L2-normalize an embedding vector."""
        norm = np.linalg.norm(embedding)
        if norm > 0:
            return embedding / norm
        return embedding

    def cosine_similarity(self, a: np.ndarray, b: np.ndarray) -> float:
        """Compute cosine similarity between two embeddings."""
        return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-10))

    def get_model_info(self) -> Dict[str, Any]:
        """Get information about the current embedding model."""
        return {
            "model_name": self.model_name,
            "embedding_dim": self.embedding_dim,
            "device": self.device,
            "normalize": self.normalize,
            "cache_size": self._cache.size() if self._cache else 0,
            "batch_size": self.batch_size,
        }
