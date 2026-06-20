"""
Tests for retrieval pipeline (retriever, evaluation).
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

pytestmark = pytest.mark.unit

import numpy as np
from rag.retriever import (
    Retriever,
    QueryExpander,
    CrossEncoderReranker,
    RetrievedDocument,
)
from rag.evaluation import (
    RAGEvaluator,
    GroundTruth,
    RetrievalResult,
    recall_at_k,
    mean_reciprocal_rank,
    ndcg_at_k,
    mean_average_precision,
    rouge_l_score,
    rouge_n_score,
    bleu_score,
    faithfulness_score,
)


# ---- QueryExpander Tests ----

def test_query_expander_basic():
    """Test basic query expansion."""
    expander = QueryExpander()
    expansions = expander.expand("What was our revenue in 2024?", num_expansions=3)

    assert len(expansions) >= 1
    assert expansions[0] == "What was our revenue in 2024?"  # Original preserved


def test_query_expander_no_llm():
    """Test rule-based expansion without LLM."""
    expander = QueryExpander()
    expansions = expander.expand("Tell me about the financial results", num_expansions=2)

    assert len(expansions) >= 1
    # Should generate some variations
    assert any(e != "Tell me about the financial results" for e in expansions)


def test_query_expander_short_query():
    """Test expansion of short queries."""
    expander = QueryExpander()
    expansions = expander.expand("Revenue 2024", num_expansions=2)

    assert len(expansions) >= 1


# ---- RetrievedDocument Tests ----

def test_retrieved_document():
    """Test RetrievedDocument creation and serialization."""
    doc = RetrievedDocument(
        chunk_id="chunk-0001",
        text="Sample document text",
        score=0.95,
        metadata={"source": "test.txt", "page": 1},
        query="test query",
        rank=1,
        retrieval_method="semantic",
    )

    assert doc.chunk_id == "chunk-0001"
    assert doc.score == 0.95

    d = doc.to_dict()
    assert d["chunk_id"] == "chunk-0001"
    assert d["score"] == 0.95
    assert d["rank"] == 1


# ---- Evaluation Metrics Tests ----

def test_recall_at_k():
    """Test recall@k computation."""
    result = RetrievalResult(
        query="test",
        retrieved_ids=["a", "b", "c", "d", "e"],
        relevant_ids=["a", "c", "f"],
        scores=[1.0, 0.9, 0.8, 0.7, 0.6],
    )

    r1 = recall_at_k(result, 1)  # a is in top 1, f is not retrieved
    assert r1 == 1.0 / 3.0  # 1 out of 3 relevant in top 1

    r3 = recall_at_k(result, 3)
    assert r3 == 2.0 / 3.0  # a and c in top 3

    r5 = recall_at_k(result, 5)
    assert r5 == 2.0 / 3.0  # Only 2 relevant documents retrieved total


def test_recall_at_k_no_relevant():
    """Test recall@k when no relevant documents."""
    result = RetrievalResult(
        query="test",
        retrieved_ids=["a", "b"],
        relevant_ids=[],
        scores=[1.0, 0.5],
    )
    assert recall_at_k(result, 5) == 0.0


def test_mrr():
    """Test MRR computation."""
    results = [
        RetrievalResult("q1", ["x", "y", "z"], ["y"], [0.5, 0.8, 0.3]),
        RetrievalResult("q2", ["a", "b", "c"], ["c"], [0.3, 0.4, 0.9]),
        RetrievalResult("q3", ["p", "q"], ["r"], [0.6, 0.4]),
    ]

    mrr = mean_reciprocal_rank(results)
    # q1: rank 2 -> 1/2 = 0.5
    # q2: rank 3 -> 1/3 = 0.333
    # q3: rank 0 -> 0
    expected = (0.5 + 0.333 + 0.0) / 3
    assert abs(mrr - expected) < 0.01


def test_ndcg():
    """Test NDCG computation."""
    result = RetrievalResult(
        "test",
        ["a", "b", "c", "d"],
        ["a", "c"],
        [1.0, 0.8, 0.7, 0.5],
    )
    ndcg = ndcg_at_k(result, 4)
    assert ndcg > 0
    assert ndcg <= 1.0


def test_map():
    """Test MAP computation."""
    results = [
        RetrievalResult("q1", ["a", "b", "c"], ["a", "c"], [1.0, 0.5, 0.8]),
    ]
    map_score = mean_average_precision(results)
    assert map_score > 0
    assert map_score <= 1.0


# ---- Generation Metrics Tests ----

def test_rouge_l():
    """Test ROUGE-L score."""
    ref = "The quick brown fox jumps over the lazy dog"
    hyp = "The quick brown fox jumps over the lazy dog"
    assert abs(rouge_l_score(ref, hyp) - 1.0) < 0.01

    # Different text
    hyp2 = "A completely different sentence entirely"
    score = rouge_l_score(ref, hyp2)
    assert score < 0.5  # Low but non-zero due to common words


def test_rouge_n():
    """Test ROUGE-N scores."""
    ref = "the cat sat on the mat"
    hyp = "the cat sat on a mat"

    r1 = rouge_n_score(ref, hyp, n=1)
    assert r1 > 0.8  # Most unigrams match

    r2 = rouge_n_score(ref, hyp, n=2)
    assert r2 > 0.5  # Some bigrams match


def test_bleu():
    """Test BLEU score."""
    ref = "the cat sat on the mat"
    hyp = "the cat sat on the mat"
    assert abs(bleu_score(ref, hyp) - 1.0) < 0.01

    # No overlap
    hyp2 = "completely unrelated"
    assert bleu_score(ref, hyp2) == 0.0


def test_faithfulness():
    """Test faithfulness score."""
    response = "Revenue grew 23% according to [1] the annual report"
    context = ["The annual report shows revenue grew 23% in 2024"]

    score = faithfulness_score(response, context)
    assert score > 0.5  # High overlap with context


def test_rouge_empty():
    """Test ROUGE with empty inputs."""
    assert rouge_l_score("", "test") == 0.0
    assert rouge_n_score("test", "", n=1) == 0.0


# ---- RAGEvaluator Tests ----

def test_evaluator_basic():
    """Test basic evaluator setup."""
    evaluator = RAGEvaluator()

    gt = GroundTruth(
        query="What was revenue?",
        relevant_chunk_ids=["chunk1", "chunk2"],
        expected_answer="Revenue was $1.2B",
    )
    evaluator.add_ground_truth(gt)
    assert len(evaluator.ground_truths) == 1


def test_evaluator_retrieval():
    """Test retrieval evaluation."""
    evaluator = RAGEvaluator()
    evaluator.add_ground_truths([
        GroundTruth("q1", ["a", "b"]),
        GroundTruth("q2", ["c"]),
    ])

    def mock_retrieve(query):
        if "q1" in query:
            return ["a", "d", "e"]
        return ["c", "f"]

    report = evaluator.evaluate_retrieval(mock_retrieve, k_values=[1, 3])
    assert report.num_queries == 2
    assert "recall@1" in report.retrieval_metrics
    assert "mrr" in report.retrieval_metrics
    assert len(report.per_query_results) == 2


def test_evaluator_generation():
    """Test generation evaluation."""
    evaluator = RAGEvaluator()
    evaluator.add_ground_truths([
        GroundTruth("q1", ["a"], expected_answer="Revenue grew 23%"),
        GroundTruth("q2", ["b"], expected_answer="Costs decreased 5%"),
    ])

    def mock_generate(query):
        return "Revenue grew 23%"

    report = evaluator.evaluate_generation(mock_generate)
    assert "rouge_1" in report.generation_metrics


# ---- Run Tests ----

if __name__ == "__main__":
    test_query_expander_basic()
    print("✓ test_query_expander_basic")
    test_query_expander_no_llm()
    print("✓ test_query_expander_no_llm")
    test_query_expander_short_query()
    print("✓ test_query_expander_short_query")
    test_retrieved_document()
    print("✓ test_retrieved_document")
    test_recall_at_k()
    print("✓ test_recall_at_k")
    test_recall_at_k_no_relevant()
    print("✓ test_recall_at_k_no_relevant")
    test_mrr()
    print("✓ test_mrr")
    test_ndcg()
    print("✓ test_ndcg")
    test_map()
    print("✓ test_map")
    test_rouge_l()
    print("✓ test_rouge_l")
    test_rouge_n()
    print("✓ test_rouge_n")
    test_bleu()
    print("✓ test_bleu")
    test_faithfulness()
    print("✓ test_faithfulness")
    test_rouge_empty()
    print("✓ test_rouge_empty")
    test_evaluator_basic()
    print("✓ test_evaluator_basic")
    test_evaluator_retrieval()
    print("✓ test_evaluator_retrieval")
    test_evaluator_generation()
    print("✓ test_evaluator_generation")
    print("\n✅ All retrieval and evaluation tests passed!")
