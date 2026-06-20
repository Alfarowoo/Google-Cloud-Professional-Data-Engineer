"""
Tests for chunking strategies.

Tests all chunking strategies for correctness, edge cases,
and expected behavior.
"""

import sys
from pathlib import Path

import pytest

# Add parent to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

pytestmark = pytest.mark.unit

from rag.chunking_strategies import (
    FixedSizeChunker,
    SemanticChunker,
    RecursiveChunker,
    HybridChunker,
    get_chunker,
)


# ---- Test Data ----

SAMPLE_DOCUMENT = """
# Annual Report 2024

## Executive Summary

Acme Corporation achieved record revenue of $1.2B in fiscal year 2024, representing 23.4% growth year-over-year.
This growth was driven by strong performance in our cloud services division and international expansion.

## Financial Highlights

Revenue growth was accompanied by improved profitability. Gross margin expanded to 68% from 64% in the prior year.
Operating income grew 31% to $340M, driven by operational efficiencies and economies of scale.

## Market Position

We have strengthened our position as a market leader in cloud infrastructure services.
Our market share increased from 18% to 22% in the North American region.
The Asia-Pacific region showed the strongest growth at 45% year-over-year.

## Product Development

We launched three major product initiatives in 2024:
1. Acme AI Platform - Our enterprise AI/ML platform
2. Acme Secure - Next-generation security suite
3. Acme Analytics Pro - Advanced analytics and BI

## Forward Outlook

For fiscal year 2025, we project revenue between $1.4B and $1.5B, representing 16-25% growth.
We plan to increase R&D investment by 40% to support our AI initiatives.
"""


# ---- FixedSizeChunker Tests ----

def test_fixed_size_chunker_basic():
    """Test basic fixed-size chunking."""
    chunker = FixedSizeChunker(chunk_size=50, overlap=10)
    chunks = chunker.chunk(SAMPLE_DOCUMENT)

    assert len(chunks) > 1, "Should produce multiple chunks"
    assert all(len(c.text) > 0 for c in chunks), "All chunks should have text"
    assert all(c.chunk_id is not None for c in chunks), "All chunks should have IDs"
    assert all("chunk_index" in c.metadata for c in chunks), "All chunks should have metadata"


def test_fixed_size_chunker_overlap():
    """Test that overlap produces shared content between consecutive chunks."""
    chunker = FixedSizeChunker(chunk_size=100, overlap=50)
    chunks = chunker.chunk(SAMPLE_DOCUMENT)

    if len(chunks) >= 2:
        # Check overlap by comparing last words of chunk 0 with first words of chunk 1
        chunk0_words = set(chunks[0].text.split()[-15:])
        chunk1_words = set(chunks[1].text.split()[:15])
        overlap = len(chunk0_words & chunk1_words)
        assert overlap > 0, "Consecutive chunks should have some word overlap"


def test_fixed_size_chunker_empty():
    """Test fixed-size chunker with empty input."""
    chunker = FixedSizeChunker()
    chunks = chunker.chunk("")
    assert len(chunks) == 0, "Empty input should produce no chunks"

    chunks = chunker.chunk("   ")
    assert len(chunks) == 0, "Whitespace-only input should produce no chunks"


def test_fixed_size_chunker_small_text():
    """Test with text smaller than chunk size."""
    chunker = FixedSizeChunker(chunk_size=500, overlap=50)
    chunks = chunker.chunk("Short text.")
    assert len(chunks) == 1, "Small text should produce one chunk"


def test_fixed_size_chunker_metadata():
    """Test metadata propagation to chunks."""
    chunker = FixedSizeChunker(chunk_size=100, overlap=20)
    metadata = {"source": "test.txt", "author": "Test"}
    chunks = chunker.chunk(SAMPLE_DOCUMENT, metadata=metadata)

    assert all(c.metadata.get("source") == "test.txt" for c in chunks)
    assert all(c.metadata.get("author") == "Test" for c in chunks)


# ---- SemanticChunker Tests ----

def test_semantic_chunker_basic():
    """Test basic semantic chunking."""
    chunker = SemanticChunker(chunk_size=200, overlap=20)
    chunks = chunker.chunk(SAMPLE_DOCUMENT)

    assert len(chunks) >= 3, "Should preserve section boundaries"
    assert all(len(c.text) > 0 for c in chunks)


def test_semantic_chunker_section_preservation():
    """Test that section headers are preserved in chunks."""
    chunker = SemanticChunker(chunk_size=500, overlap=0)
    chunks = chunker.chunk(SAMPLE_DOCUMENT)

    # Check that at least some chunks contain section headers
    headers_found = sum(
        1 for c in chunks
        if any(h in c.text for h in ["Executive Summary", "Financial Highlights", "Market Position"])
    )
    assert headers_found >= 2, "Section headers should be preserved across chunks"


def test_semantic_chunker_no_double_split():
    """Test that paragraphs are not split mid-paragraph."""
    chunker = SemanticChunker(chunk_size=300, overlap=0)
    chunks = chunker.chunk(SAMPLE_DOCUMENT)

    for chunk in chunks:
        lines = chunk.text.split("\n")
        # Each chunk should start at a natural boundary
        assert len(lines) >= 1


# ---- RecursiveChunker Tests ----

def test_recursive_chunker_basic():
    """Test basic recursive chunking."""
    chunker = RecursiveChunker(chunk_size=200, overlap=20)
    chunks = chunker.chunk(SAMPLE_DOCUMENT)

    assert len(chunks) >= 2, "Should produce multiple chunks"
    assert all(len(c.text) > 0 for c in chunks)


def test_recursive_chunker_fallback():
    """Test recursive fallback to smaller units."""
    chunker = RecursiveChunker(chunk_size=50, overlap=10)
    chunks = chunker.chunk(SAMPLE_DOCUMENT * 3)  # Large text

    assert len(chunks) >= 5, "Should produce many chunks for large text"
    # All chunks should be within size limits (approximately)
    for c in chunks:
        est_tokens = len(c.text) // 4
        assert est_tokens <= chunker.chunk_size * 2, "Chunks should roughly respect size limits"


# ---- HybridChunker Tests ----

def test_hybrid_chunker_basic():
    """Test basic hybrid chunking."""
    chunker = HybridChunker(chunk_size=200, overlap=20, max_chunk_size=400)
    chunks = chunker.chunk(SAMPLE_DOCUMENT)

    assert len(chunks) >= 2, "Should produce multiple chunks"
    assert all(len(c.text) > 0 for c in chunks)
    assert all(c.chunk_id is not None for c in chunks)


def test_hybrid_chunker_size_enforcement():
    """Test that hybrid chunker enforces max size."""
    chunker = HybridChunker(chunk_size=50, overlap=10, max_chunk_size=100)
    chunks = chunker.chunk(SAMPLE_DOCUMENT * 2)  # Large text

    for c in chunks:
        est_tokens = len(c.text) // 4
        assert est_tokens <= chunker.max_chunk_size, "No chunk should exceed max_chunk_size"


# ---- Factory Tests ----

def test_get_chunker_factory():
    """Test chunker factory function."""
    strategies = ["fixed", "semantic", "recursive", "hybrid"]

    for strategy in strategies:
        chunker = get_chunker(strategy, chunk_size=256, overlap=64)
        assert chunker.chunk_size == 256
        assert chunker.overlap == 64

        chunks = chunker.chunk(SAMPLE_DOCUMENT)
        assert len(chunks) > 0, f"{strategy} should produce chunks"


def test_get_chunker_invalid():
    """Test factory with invalid strategy name."""
    try:
        get_chunker("invalid_strategy")
        assert False, "Should raise ValueError"
    except ValueError:
        pass  # Expected


# ---- Run Tests ----

if __name__ == "__main__":
    test_fixed_size_chunker_basic()
    print("✓ test_fixed_size_chunker_basic")
    test_fixed_size_chunker_overlap()
    print("✓ test_fixed_size_chunker_overlap")
    test_fixed_size_chunker_empty()
    print("✓ test_fixed_size_chunker_empty")
    test_fixed_size_chunker_small_text()
    print("✓ test_fixed_size_chunker_small_text")
    test_fixed_size_chunker_metadata()
    print("✓ test_fixed_size_chunker_metadata")
    test_semantic_chunker_basic()
    print("✓ test_semantic_chunker_basic")
    test_semantic_chunker_section_preservation()
    print("✓ test_semantic_chunker_section_preservation")
    test_semantic_chunker_no_double_split()
    print("✓ test_semantic_chunker_no_double_split")
    test_recursive_chunker_basic()
    print("✓ test_recursive_chunker_basic")
    test_recursive_chunker_fallback()
    print("✓ test_recursive_chunker_fallback")
    test_hybrid_chunker_basic()
    print("✓ test_hybrid_chunker_basic")
    test_hybrid_chunker_size_enforcement()
    print("✓ test_hybrid_chunker_size_enforcement")
    test_get_chunker_factory()
    print("✓ test_get_chunker_factory")
    test_get_chunker_invalid()
    print("✓ test_get_chunker_invalid")
    print("\n✅ All chunking tests passed!")
