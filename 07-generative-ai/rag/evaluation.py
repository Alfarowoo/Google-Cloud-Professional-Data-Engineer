"""
RAG Evaluation Framework

Comprehensive evaluation metrics for RAG pipelines:
- Retrieval metrics (Recall@k, MRR, NDCG)
- Generation metrics (ROUGE, faithfulness)
- End-to-end tests with ground truth
- A/B comparison of strategies

Mirrors GCP evaluation frameworks for Vertex AI Search
and Generative AI Studio.
"""

import re
import math
from collections import Counter
from typing import List, Optional, Dict, Any, Callable, Tuple
from dataclasses import dataclass, field

import numpy as np


@dataclass
class GroundTruth:
    """A single ground truth data point."""
    query: str
    relevant_chunk_ids: List[str]
    expected_answer: Optional[str] = None
    expected_sources: Optional[List[str]] = None
    category: str = "general"


@dataclass
class RetrievalResult:
    """Result of a retrieval evaluation."""
    query: str
    retrieved_ids: List[str]
    relevant_ids: List[str]
    scores: List[float]

    @property
    def num_relevant(self) -> int:
        return len(set(self.retrieved_ids) & set(self.relevant_ids))

    @property
    def precision(self) -> float:
        if not self.retrieved_ids:
            return 0.0
        return self.num_relevant / len(self.retrieved_ids)

    @property
    def recall(self) -> float:
        if not self.relevant_ids:
            return 0.0
        return self.num_relevant / len(self.relevant_ids)


# ---- Retrieval Metrics ----

def recall_at_k(results: RetrievalResult, k: int) -> float:
    """
    Recall@k: fraction of relevant documents retrieved in top-k.

    Mirrors Vertex AI Search's recall metric.
    """
    if not results.relevant_ids:
        return 0.0

    top_k_ids = results.retrieved_ids[:k]
    relevant_retrieved = len(set(top_k_ids) & set(results.relevant_ids))
    return relevant_retrieved / len(results.relevant_ids)


def mean_reciprocal_rank(results_list: List[RetrievalResult]) -> float:
    """
    MRR (Mean Reciprocal Rank): average of reciprocal rank of
    the first relevant document.

    Mirrors standard information retrieval evaluation.
    """
    if not results_list:
        return 0.0

    reciprocal_ranks = []
    for results in results_list:
        rank = 0
        for i, doc_id in enumerate(results.retrieved_ids, 1):
            if doc_id in results.relevant_ids:
                rank = i
                break
        reciprocal_ranks.append(1.0 / rank if rank > 0 else 0.0)

    return sum(reciprocal_ranks) / len(reciprocal_ranks)


def ndcg_at_k(results: RetrievalResult, k: int) -> float:
    """
    NDCG@k (Normalized Discounted Cumulative Gain).

    Measures ranking quality considering position.
    """
    # Create relevance vector for retrieved documents
    relevance = [
        1 if doc_id in results.relevant_ids else 0
        for doc_id in results.retrieved_ids[:k]
    ]

    if not relevance:
        return 0.0

    # Calculate DCG
    dcg = relevance[0]
    for i in range(1, len(relevance)):
        dcg += relevance[i] / math.log2(i + 1)

    # Calculate IDCG (ideal ordering)
    ideal_relevance = sorted(relevance, reverse=True)
    idcg = ideal_relevance[0]
    for i in range(1, len(ideal_relevance)):
        idcg += ideal_relevance[i] / math.log2(i + 1)

    return dcg / idcg if idcg > 0 else 0.0


def mean_average_precision(results_list: List[RetrievalResult]) -> float:
    """
    MAP (Mean Average Precision): average precision across
    all queries, averaging over recall levels.
    """
    if not results_list:
        return 0.0

    avg_precisions = []
    for results in results_list:
        hits = 0
        sum_precisions = 0.0
        for i, doc_id in enumerate(results.retrieved_ids, 1):
            if doc_id in results.relevant_ids:
                hits += 1
                sum_precisions += hits / i

        if results.relevant_ids:
            avg_precisions.append(sum_precisions / len(results.relevant_ids))
        else:
            avg_precisions.append(0.0)

    return sum(avg_precisions) / len(avg_precisions)


# ---- Generation Metrics ----

def rouge_l_score(reference: str, hypothesis: str) -> float:
    """
    ROUGE-L: measures longest common subsequence (LCS) between
    reference and hypothesis.

    Mirrors standard summarization evaluation.
    """
    if not reference or not hypothesis:
        return 0.0

    ref_tokens = reference.lower().split()
    hyp_tokens = hypothesis.lower().split()

    # LCS using DP
    m, n = len(ref_tokens), len(hyp_tokens)
    dp = [[0] * (n + 1) for _ in range(m + 1)]

    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if ref_tokens[i - 1] == hyp_tokens[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])

    lcs_length = dp[m][n]

    # Precision, Recall, F1
    precision = lcs_length / n if n > 0 else 0
    recall = lcs_length / m if m > 0 else 0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0

    return f1


def rouge_n_score(reference: str, hypothesis: str, n: int = 1) -> float:
    """
    ROUGE-N: measures n-gram overlap between reference and hypothesis.

    ROUGE-1 for unigrams, ROUGE-2 for bigrams.
    """
    if not reference or not hypothesis:
        return 0.0

    def get_ngrams(text: str, n: int) -> Counter:
        tokens = text.lower().split()
        ngrams = [' '.join(tokens[i:i + n]) for i in range(len(tokens) - n + 1)]
        return Counter(ngrams)

    ref_ngrams = get_ngrams(reference, n)
    hyp_ngrams = get_ngrams(hypothesis, n)

    # Count overlapping n-grams
    overlap = sum((ref_ngrams & hyp_ngrams).values())
    ref_total = sum(ref_ngrams.values())
    hyp_total = sum(hyp_ngrams.values())

    precision = overlap / hyp_total if hyp_total > 0 else 0
    recall = overlap / ref_total if ref_total > 0 else 0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0

    return f1


def bleu_score(reference: str, hypothesis: str, max_n: int = 4) -> float:
    """
    BLEU score: measures n-gram precision with brevity penalty.

    Mirrors standard machine translation evaluation.
    """
    if not reference or not hypothesis:
        return 0.0

    ref_tokens = reference.lower().split()
    hyp_tokens = hypothesis.lower().split()

    # Brevity penalty
    bp = min(1.0, math.exp(1 - len(ref_tokens) / max(len(hyp_tokens), 1)))

    # N-gram precision
    precisions = []
    for n in range(1, min(max_n, 4) + 1):
        ref_ngrams = Counter([' '.join(ref_tokens[i:i + n])
                              for i in range(len(ref_tokens) - n + 1)])
        hyp_ngrams = Counter([' '.join(hyp_tokens[i:i + n])
                              for i in range(len(hyp_tokens) - n + 1)])

        overlap = sum((ref_ngrams & hyp_ngrams).values())
        total = sum(hyp_ngrams.values())

        precision = overlap / total if total > 0 else 0
        precisions.append(precision)

    # Geometric mean
    if any(p == 0 for p in precisions):
        return 0.0

    geo_mean = math.exp(sum(math.log(p) for p in precisions) / len(precisions))
    return bp * geo_mean


def faithfulness_score(
    response: str,
    context_chunks: List[str],
) -> float:
    """
    Faithfulness: measures if the response is grounded in the context.

    Checks if claims in the response can be traced back to the
    provided context passages. Higher score = more faithful.

    This is a simplified version. Production GCP would use
    Vertex AI's groundedness checking.
    """
    if not response or not context_chunks:
        return 0.0

    response_tokens = set(response.lower().split())
    context_text = " ".join(context_chunks).lower()
    context_tokens = set(context_text.split())

    # Check what fraction of response tokens appear in context
    overlap = len(response_tokens & context_tokens)
    total = len(response_tokens)

    # Also check for cited sources
    citation_count = len(re.findall(r'\[\d+\]', response))
    has_citations = citation_count > 0

    # Base score on token overlap
    if total == 0:
        return 0.0

    token_faithfulness = overlap / total

    # Bonus for citations
    citation_bonus = 0.1 if has_citations else 0.0

    return min(1.0, token_faithfulness + citation_bonus)


# ---- Comprehensive Evaluation ----

@dataclass
class EvaluationReport:
    """Comprehensive evaluation report for a RAG pipeline."""
    retrieval_metrics: Dict[str, float] = field(default_factory=dict)
    generation_metrics: Dict[str, float] = field(default_factory=dict)
    per_query_results: List[Dict[str, Any]] = field(default_factory=list)
    num_queries: int = 0
    pipeline_name: str = "default"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pipeline_name": self.pipeline_name,
            "num_queries": self.num_queries,
            "retrieval_metrics": self.retrieval_metrics,
            "generation_metrics": self.generation_metrics,
            "per_query_results": self.per_query_results,
        }


class RAGEvaluator:
    """
    End-to-end RAG evaluation.

    Evaluates both retrieval and generation quality.
    Supports A/B comparison of different strategies.
    """

    def __init__(self):
        self.ground_truths: List[GroundTruth] = []

    def add_ground_truth(self, gt: GroundTruth) -> None:
        """Add a ground truth data point."""
        self.ground_truths.append(gt)

    def add_ground_truths(self, gts: List[GroundTruth]) -> None:
        """Add multiple ground truth data points."""
        self.ground_truths.extend(gts)

    def evaluate_retrieval(
        self,
        retrieve_fn: Callable[[str], List[str]],
        k_values: List[int] = None,
    ) -> EvaluationReport:
        """
        Evaluate retrieval performance.

        Args:
            retrieve_fn: Function that takes a query and returns list of chunk IDs
            k_values: List of k values for recall@k evaluation

        Returns:
            EvaluationReport with retrieval metrics
        """
        if k_values is None:
            k_values = [1, 3, 5, 10]

        all_results = []
        for gt in self.ground_truths:
            retrieved_ids = retrieve_fn(gt.query)
            result = RetrievalResult(
                query=gt.query,
                retrieved_ids=retrieved_ids,
                relevant_ids=gt.relevant_chunk_ids,
                scores=[1.0] * len(retrieved_ids),
            )
            all_results.append(result)

        # Calculate metrics
        report = EvaluationReport(
            num_queries=len(self.ground_truths),
            pipeline_name="retrieval_eval",
        )

        # Recall@k for each k
        for k in k_values:
            recalls = [recall_at_k(r, k) for r in all_results]
            report.retrieval_metrics[f"recall@{k}"] = sum(recalls) / len(recalls) if recalls else 0.0

        # MRR
        report.retrieval_metrics["mrr"] = mean_reciprocal_rank(all_results)

        # MAP
        report.retrieval_metrics["map"] = mean_average_precision(all_results)

        # NDCG@10
        ndcg_values = [ndcg_at_k(r, 10) for r in all_results]
        report.retrieval_metrics["ndcg@10"] = sum(ndcg_values) / len(ndcg_values) if ndcg_values else 0.0

        # Per-query results
        for r in all_results:
            report.per_query_results.append({
                "query": r.query,
                "precision": r.precision,
                "recall": r.recall,
                "num_relevant": r.num_relevant,
                "num_retrieved": len(r.retrieved_ids),
            })

        return report

    def evaluate_generation(
        self,
        generate_fn: Callable[[str], str],
    ) -> EvaluationReport:
        """
        Evaluate generation quality.

        Args:
            generate_fn: Function that takes a query and returns generated text

        Returns:
            EvaluationReport with generation metrics
        """
        report = EvaluationReport(
            num_queries=len(self.ground_truths),
            pipeline_name="generation_eval",
        )

        for gt in self.ground_truths:
            if gt.expected_answer is None:
                continue

            generated = generate_fn(gt.query)

            # ROUGE scores
            rouge_1 = rouge_n_score(gt.expected_answer, generated, n=1)
            rouge_2 = rouge_n_score(gt.expected_answer, generated, n=2)
            rouge_l = rouge_l_score(gt.expected_answer, generated)

            # BLEU score
            bleu = bleu_score(gt.expected_answer, generated)

            # Faithfulness
            faith = faithfulness_score(generated, [])

            # Store
            report.generation_metrics[f"rouge_1"] = \
                report.generation_metrics.get("rouge_1", 0) + rouge_1
            report.generation_metrics[f"rouge_2"] = \
                report.generation_metrics.get("rouge_2", 0) + rouge_2
            report.generation_metrics[f"rouge_l"] = \
                report.generation_metrics.get("rouge_l", 0) + rouge_l
            report.generation_metrics[f"bleu"] = \
                report.generation_metrics.get("bleu", 0) + bleu
            report.generation_metrics[f"faithfulness"] = \
                report.generation_metrics.get("faithfulness", 0) + faith

            report.per_query_results.append({
                "query": gt.query,
                "rouge_1": rouge_1,
                "rouge_2": rouge_2,
                "rouge_l": rouge_l,
                "bleu": bleu,
                "faithfulness": faith,
            })

        # Average metrics
        n = len([gt for gt in self.ground_truths if gt.expected_answer])
        if n > 0:
            for key in report.generation_metrics:
                report.generation_metrics[key] /= n

        return report

    def compare_strategies(
        self,
        strategy_a_name: str,
        strategy_a_fn: Callable[[str], str],
        strategy_b_name: str,
        strategy_b_fn: Callable[[str], str],
    ) -> Dict[str, Any]:
        """
        A/B comparison of two RAG strategies.

        Returns comparison report showing which strategy performs better.
        """
        eval_a = self.evaluate_retrieval(strategy_a_fn)
        eval_b = self.evaluate_retrieval(strategy_b_fn)

        comparison = {
            "strategy_a": strategy_a_name,
            "strategy_b": strategy_b_name,
            "metrics": {},
            "winner": None,
        }

        a_wins = 0
        b_wins = 0

        all_metrics = set(list(eval_a.retrieval_metrics.keys()) +
                          list(eval_a.generation_metrics.keys()))

        for metric in all_metrics:
            val_a = eval_a.retrieval_metrics.get(metric) or eval_a.generation_metrics.get(metric) or 0
            val_b = eval_b.retrieval_metrics.get(metric) or eval_b.generation_metrics.get(metric) or 0

            comparison["metrics"][metric] = {
                strategy_a_name: val_a,
                strategy_b_name: val_b,
                "diff": val_a - val_b,
                "better": strategy_a_name if val_a > val_b else strategy_b_name,
            }

            if val_a > val_b:
                a_wins += 1
            elif val_b > val_a:
                b_wins += 1

        if a_wins > b_wins:
            comparison["winner"] = strategy_a_name
        elif b_wins > a_wins:
            comparison["winner"] = strategy_b_name
        else:
            comparison["winner"] = "tie"

        return comparison
