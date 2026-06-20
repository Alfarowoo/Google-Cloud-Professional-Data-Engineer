"""
Tests for embedding pipeline and vector store.
"""

import sys
import tempfile
import shutil
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

pytestmark = pytest.mark.unit

import numpy as np
from embeddings.embedding_pipeline import EmbeddingPipeline, EmbeddingCache
from embeddings.vector_store import VectorStore, SearchResult


# ---- EmbeddingCache Tests ----

def test_cache_basic():
    """Test basic cache operations."""
    cache_dir = tempfile.mkdtemp()
    try:
        cache = EmbeddingCache(cache_dir)
        text = "test text"
        model = "test-model"
        embedding = np.array([0.1, 0.2, 0.3], dtype=np.float32)

        # Should not exist initially
        assert cache.get(text, model) is None

        # Set and retrieve
        cache.set(text, model, embedding)
        retrieved = cache.get(text, model)
        assert retrieved is not None
        assert np.allclose(retrieved, embedding)

        # Size tracking
        assert cache.size() == 1

        # Clear
        cache.clear()
        assert cache.size() == 0
    finally:
        shutil.rmtree(cache_dir)


def test_cache_miss():
    """Test cache miss for different texts."""
    cache_dir = tempfile.mkdtemp()
    try:
        cache = EmbeddingCache(cache_dir)
        cache.set("text1", "model1", np.array([1.0, 2.0]))

        # Different text should miss
        assert cache.get("text2", "model1") is None

        # Same text, different model should miss
        assert cache.get("text1", "model2") is None
    finally:
        shutil.rmtree(cache_dir)


# ---- EmbeddingPipeline Tests ----

def _test_pipeline_basic():
    """Test basic embedding generation.
    
    NOTE: This test requires sentence-transformers installed.
    It's skipped by default since it downloads a model.
    """
    pipeline = EmbeddingPipeline(
        model_name="all-MiniLM-L6-v2",
        use_cache=False,
    )

    embedding = pipeline.embed_text("Hello world")
    assert embedding is not None
    assert len(embedding) == 384  # all-MiniLM-L6-v2 dimension
    assert isinstance(embedding, np.ndarray)
    assert embedding.dtype == np.float32


def _test_pipeline_normalization():
    """Test embedding normalization.
    
    NOTE: Requires sentence-transformers.
    """
    pipeline = EmbeddingPipeline(
        model_name="all-MiniLM-L6-v2",
        normalize=True,
        use_cache=False,
    )

    embedding = pipeline.embed_text("Test normalization")
    norm = np.linalg.norm(embedding)
    assert abs(norm - 1.0) < 0.001  # Should be unit vector


def test_cosine_similarity():
    """Test cosine similarity computation."""
    pipeline = EmbeddingPipeline(
        model_name="all-MiniLM-L6-v2",
        use_cache=False,
    )

    a = np.array([1.0, 0.0, 0.0])
    b = np.array([0.0, 1.0, 0.0])
    c = np.array([1.0, 0.0, 0.0])

    assert abs(pipeline.cosine_similarity(a, b)) < 0.01  # Orthogonal
    assert abs(pipeline.cosine_similarity(a, c) - 1.0) < 0.01  # Identical


# ---- VectorStore Tests ----

def test_vector_store_operations():
    """Test CRUD operations on vector store."""
    import tempfile
    temp_dir = tempfile.mkdtemp()
    store_path = Path(temp_dir) / "chroma_test"

    try:
        store = VectorStore(
            collection_name="test_collection",
            persist_directory=str(store_path),
            embedding_dim=4,
        )

        # Add documents
        ids = ["doc1", "doc2", "doc3"]
        embeddings = [
            np.array([1.0, 0.0, 0.0, 0.0]),
            np.array([0.0, 1.0, 0.0, 0.0]),
            np.array([0.0, 0.0, 1.0, 0.0]),
        ]
        texts = ["Document about apples", "Document about oranges", "Document about bananas"]
        metadatas = [{"category": "fruit"}, {"category": "fruit"}, {"category": "fruit"}]

        store.add_documents(ids, embeddings, texts, metadatas)
        assert store.count() == 3

        # Search by embedding
        query_emb = np.array([1.0, 0.0, 0.0, 0.0])
        results = store.similarity_search(query_emb, k=2)
        assert len(results) == 2
        assert results[0].id == "doc1"  # Most similar to query
        assert results[0].score > 0

        # Search by text (requires embedding function)
        results = store.search_by_text(
            "apples",
            embedding_fn=lambda x: np.array([1.0, 0.0, 0.0, 0.0]),
            k=2,
        )
        assert len(results) > 0

        # Get single document
        doc = store.get_document("doc1")
        assert doc is not None
        assert doc.text == "Document about apples"

        # Update document
        updated = store.update_document(
            "doc1",
            text="Updated document about apples",
            metadata={"category": "fruit", "updated": True},
        )
        assert updated
        updated_doc = store.get_document("doc1")
        assert updated_doc.text == "Updated document about apples"

        # Delete document
        deleted = store.delete_document("doc3")
        assert deleted
        assert store.count() == 2

        # Collection stats
        stats = store.get_collection_stats()
        assert stats["total_documents"] == 2
        assert stats["collection_name"] == "test_collection"

        # Clean up
        store.delete_collection()
    finally:
        shutil.rmtree(temp_dir)


def test_vector_store_empty_search():
    """Test search on empty store."""
    import tempfile
    temp_dir = tempfile.mkdtemp()
    store_path = Path(temp_dir) / "chroma_empty"

    try:
        store = VectorStore(
            collection_name="empty_test",
            persist_directory=str(store_path),
            embedding_dim=4,
        )

        results = store.similarity_search(
            np.array([1.0, 0.0, 0.0, 0.0]),
            k=5,
        )
        assert len(results) == 0  # Empty store returns no results
    finally:
        shutil.rmtree(temp_dir)


def test_vector_store_filter():
    """Test filtered search."""
    import tempfile
    temp_dir = tempfile.mkdtemp()
    store_path = Path(temp_dir) / "chroma_filter"

    try:
        store = VectorStore(
            collection_name="filter_test",
            persist_directory=str(store_path),
            embedding_dim=4,
        )

        # Add documents with different metadata
        store.add_documents(
            ids=["d1", "d2", "d3"],
            embeddings=[
                np.array([1.0, 0.0, 0.0, 0.0]),
                np.array([0.0, 1.0, 0.0, 0.0]),
                np.array([0.0, 0.0, 1.0, 0.0]),
            ],
            texts=["Finance Q1 report", "Marketing plan", "Engineering roadmap"],
            metadatas=[
                {"department": "finance", "year": 2024},
                {"department": "marketing", "year": 2024},
                {"department": "engineering", "year": 2025},
            ],
        )

        # Filter by department
        results = store.similarity_search(
            np.array([0.5, 0.5, 0.5, 0.0]),
            k=10,
            filter_criteria={"department": "finance"},
        )
        assert len(results) == 1
        assert results[0].id == "d1"

        # Filter by year
        results = store.similarity_search(
            np.array([0.5, 0.5, 0.5, 0.0]),
            k=10,
            filter_criteria={"year": 2025},
        )
        assert len(results) == 1
        assert results[0].id == "d3"
    finally:
        shutil.rmtree(temp_dir)


# ---- SearchResult Tests ----

def test_search_result_to_dict():
    """Test SearchResult serialization."""
    result = SearchResult(
        id="test_id",
        text="test text",
        score=0.95,
        metadata={"source": "test.txt"},
    )
    d = result.to_dict()
    assert d["id"] == "test_id"
    assert d["text"] == "test text"
    assert d["score"] == 0.95
    assert d["metadata"]["source"] == "test.txt"


# ---- Run Tests ----

if __name__ == "__main__":
    test_cache_basic()
    print("✓ test_cache_basic")
    test_cache_miss()
    print("✓ test_cache_miss")
    test_cosine_similarity()
    print("✓ test_cosine_similarity")
    test_vector_store_operations()
    print("✓ test_vector_store_operations")
    test_vector_store_empty_search()
    print("✓ test_vector_store_empty_search")
    test_vector_store_filter()
    print("✓ test_vector_store_filter")
    test_search_result_to_dict()
    print("✓ test_search_result_to_dict")
    print("\n✅ All embedding tests passed!")
    print("\nNOTE: Full embedding pipeline tests require sentence-transformers.")
    print("Run with: pip install sentence-transformers")
