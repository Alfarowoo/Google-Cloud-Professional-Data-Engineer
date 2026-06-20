"""
Integration tests for the RAG pipeline.

Tests end-to-end workflows with mock/stub components
to avoid requiring all dependencies.
"""

import sys
import os
import tempfile
import json
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

pytestmark = pytest.mark.integration

from rag.document_processor import DocumentProcessor, ProcessedDocument
from rag.run_pipeline import RAGPipeline


# ---- Test Data ----

SAMPLE_MD = """# Test Document

## Section 1

This is a test document for the RAG pipeline integration tests.
It contains multiple paragraphs and sections for testing.

## Section 2

The quick brown fox jumps over the lazy dog.
This is another paragraph in section 2.

## Section 3

Final section with some content for testing.
"""

SAMPLE_CSV = """quarter,revenue,growth
Q1 2024,250000000,22.5
Q2 2024,300000000,24.1
Q3 2024,320000000,23.8
Q4 2024,330000000,23.2
"""


# ---- DocumentProcessor Integration Tests ----

def test_doc_processor_markdown():
    """Test processing a markdown file."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(SAMPLE_MD)
        tmp_path = f.name

    try:
        processor = DocumentProcessor(chunk_strategy="semantic", chunk_size=100, chunk_overlap=20)
        doc = processor.process_file(tmp_path)

        assert doc.filename.endswith(".md")
        assert doc.file_type == "md"
        assert len(doc.content) > 0
        assert len(doc.chunks) >= 2
        assert doc.metadata.get("title") is not None
        assert "sections" in doc.metadata
    finally:
        os.unlink(tmp_path)


def test_doc_processor_csv():
    """Test processing a CSV file."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
        f.write(SAMPLE_CSV)
        tmp_path = f.name

    try:
        processor = DocumentProcessor(chunk_strategy="fixed", chunk_size=50, chunk_overlap=10)
        doc = processor.process_file(tmp_path)

        assert doc.file_type == "csv"
        assert len(doc.content) > 0
    finally:
        os.unlink(tmp_path)


def test_doc_processor_txt():
    """Test processing a text file."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write("Plain text content for testing.")
        tmp_path = f.name

    try:
        processor = DocumentProcessor()
        doc = processor.process_file(tmp_path)

        assert doc.file_type == "txt"
        assert "Plain text content" in doc.content
    finally:
        os.unlink(tmp_path)


def test_doc_processor_unsupported():
    """Test with unsupported file type."""
    with tempfile.NamedTemporaryFile(suffix=".xyz", delete=False) as f:
        tmp_path = f.name

    try:
        processor = DocumentProcessor()
        try:
            processor.process_file(tmp_path)
            assert False, "Should raise ValueError"
        except ValueError:
            pass  # Expected
    finally:
        os.unlink(tmp_path)


def test_doc_processor_directory():
    """Test processing a directory of files."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        # Create test files
        for i, (name, content) in enumerate([
            ("doc1.md", SAMPLE_MD),
            ("doc2.md", SAMPLE_MD),
            ("doc3.txt", "Plain text content"),
        ]):
            with open(Path(tmp_dir) / name, "w") as f:
                f.write(content)

        processor = DocumentProcessor(chunk_strategy="fixed", chunk_size=200, chunk_overlap=20)
        docs = processor.process_directory(tmp_dir, recursive=False)

        assert len(docs) == 3
        # Each doc should have chunks
        for doc in docs:
            assert len(doc.chunks) > 0


# ---- RAGPipeline Integration Tests ----

def test_pipeline_initialization():
    """Test pipeline initialization."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        pipeline = RAGPipeline(
            chunk_strategy="fixed",
            chunk_size=200,
            chunk_overlap=20,
            vector_store_path=str(Path(tmp_dir) / "chroma_test"),
            collection_name="test_integration",
            verbose=False,
        )

        assert pipeline.doc_processor is not None
        assert pipeline.embedding_pipeline is not None
        assert pipeline.vector_store is not None
        assert pipeline.retriever is not None
        assert pipeline.generator is not None
        assert pipeline.security is not None


def test_pipeline_load_markdown():
    """Test pipeline loading markdown documents."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        # Create test document
        doc_path = Path(tmp_dir) / "test.md"
        with open(doc_path, "w") as f:
            f.write(SAMPLE_MD)

        pipeline = RAGPipeline(
            vector_store_path=str(Path(tmp_dir) / "chroma"),
            collection_name="test_load",
            verbose=False,
        )

        num_loaded = pipeline.load_documents(str(doc_path))
        assert num_loaded == 1
        assert len(pipeline.documents) == 1


def test_pipeline_load_directory():
    """Test pipeline loading directory of documents."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        # Create test documents
        for name in ["doc1.md", "doc2.txt"]:
            with open(Path(tmp_dir) / name, "w") as f:
                f.write(SAMPLE_MD if name.endswith(".md") else "Plain text")

        pipeline = RAGPipeline(
            vector_store_path=str(Path(tmp_dir) / "chroma"),
            collection_name="test_dir_load",
            verbose=False,
        )

        num_loaded = pipeline.load_documents(tmp_dir)
        assert num_loaded == 2


def test_pipeline_query_no_index():
    """Test query when no documents are indexed."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        pipeline = RAGPipeline(
            vector_store_path=str(Path(tmp_dir) / "chroma"),
            collection_name="test_no_index",
            verbose=False,
        )

        result = pipeline.query("What is the revenue?")
        assert result["error"] is False
        assert "could not find" in result["answer"].lower()


def test_pipeline_stats():
    """Test pipeline statistics."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        pipeline = RAGPipeline(
            vector_store_path=str(Path(tmp_dir) / "chroma"),
            collection_name="test_stats",
            verbose=False,
        )

        stats = pipeline.get_pipeline_stats()
        assert "documents_loaded" in stats
        assert "vector_store_size" in stats
        assert "embedding_model" in stats


def test_pipeline_save_load():
    """Test pipeline state persistence."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        doc_path = Path(tmp_dir) / "test.md"
        with open(doc_path, "w") as f:
            f.write(SAMPLE_MD)

        pipeline = RAGPipeline(
            vector_store_path=str(Path(tmp_dir) / "chroma"),
            collection_name="test_persist",
            verbose=False,
        )

        # Load and index
        pipeline.load_documents(str(doc_path))
        
        # Save state
        save_path = Path(tmp_dir) / "pipeline_state"
        pipeline.save_pipeline(str(save_path))
        
        # Verify state file exists
        assert (save_path / "pipeline_state.json").exists()


def test_pipeline_security_block():
    """Test security blocking in pipeline."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        pipeline = RAGPipeline(
            vector_store_path=str(Path(tmp_dir) / "chroma"),
            collection_name="test_security",
            verbose=False,
            security_enabled=True,
        )

        # Query with PII should be blocked
        result = pipeline.query("My email is john@test.com")
        assert result.get("error") is True
        assert "blocked" in result.get("message", "").lower()


# ---- Run Tests ----

if __name__ == "__main__":
    test_doc_processor_markdown()
    print("✓ test_doc_processor_markdown")
    test_doc_processor_csv()
    print("✓ test_doc_processor_csv")
    test_doc_processor_txt()
    print("✓ test_doc_processor_txt")
    test_doc_processor_unsupported()
    print("✓ test_doc_processor_unsupported")
    test_doc_processor_directory()
    print("✓ test_doc_processor_directory")
    test_pipeline_initialization()
    print("✓ test_pipeline_initialization")
    test_pipeline_load_markdown()
    print("✓ test_pipeline_load_markdown")
    test_pipeline_load_directory()
    print("✓ test_pipeline_load_directory")
    test_pipeline_query_no_index()
    print("✓ test_pipeline_query_no_index")
    test_pipeline_stats()
    print("✓ test_pipeline_stats")
    test_pipeline_save_load()
    print("✓ test_pipeline_save_load")
    test_pipeline_security_block()
    print("✓ test_pipeline_security_block")
    print("\n✅ All integration tests passed!")
