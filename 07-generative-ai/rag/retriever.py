"""
Retrieval Pipeline

End-to-end retrieval with:
- Query expansion (generates query variations)
- Hybrid retrieval (semantic + keyword)
- Reranking with cross-encoder
- Context window assembly
- Relevance scoring

This mirrors GCP's Vertex AI Search + Ranking but runs locally.
"""

import re
import math
from typing import List, Optional, Dict, Any, Callable, Tuple
from dataclasses import dataclass, field

import numpy as np


@dataclass
class RetrievedDocument:
    """Represents a retrieved document with relevance information."""
    chunk_id: str
    text: str
    score: float
    metadata: Dict[str, Any] = field(default_factory=dict)
    query: Optional[str] = None
    rank: int = 0
    retrieval_method: str = "semantic"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "text": self.text,
            "score": self.score,
            "metadata": self.metadata,
            "rank": self.rank,
            "retrieval_method": self.retrieval_method,
        }


class QueryExpander:
    """
    Query expansion generates variations of the user's query
    to improve retrieval recall.

    Strategy: Generates alternative formulations using:
    1. Synonym substitution
    2. Decomposition (breaking complex queries)
    3. Specificity variation (more/less detailed)
    """

    def __init__(self, llm_generate_fn: Optional[Callable] = None):
        """
        Args:
            llm_generate_fn: Optional LLM function for generating expansions.
                If None, uses rule-based expansion.
        """
        self.llm_generate_fn = llm_generate_fn

    def expand(self, query: str, num_expansions: int = 3) -> List[str]:
        """
        Generate query variations to improve recall.

        Returns the original query plus variations.
        """
        variations = [query]  # Always include the original

        if self.llm_generate_fn:
            try:
                llm_variations = self._llm_expand(query, num_expansions)
                variations.extend(llm_variations)
            except Exception:
                variations.extend(self._rule_based_expand(query, num_expansions))
        else:
            variations.extend(self._rule_based_expand(query, num_expansions))

        return variations[:num_expansions + 1]

    def _rule_based_expand(self, query: str, n: int) -> List[str]:
        """Simple rule-based query expansion."""
        expansions = []

        # 1. Remove stop words for a concise version
        stop_words = {'a', 'an', 'the', 'is', 'are', 'was', 'were',
                      'in', 'on', 'at', 'to', 'for', 'of', 'with',
                      'and', 'or', 'but', 'what', 'how', 'who',
                      'could', 'would', 'should', 'tell', 'me', 'about'}
        words = query.lower().split()
        concise = " ".join(w for w in words if w not in stop_words)
        if concise and concise != query.lower():
            expansions.append(concise)

        # 2. Extract key noun phrases (basic)
        key_terms = [w for w in words if len(w) > 4 and w not in stop_words]
        if key_terms:
            expansions.append(" ".join(key_terms))

        # 3. Question to statement conversion
        if query.strip().endswith("?"):
            statement = query.strip().rstrip("?").strip()
            expansions.append(statement)

        # 4. Add "information about" prefix for lookups
        if not query.lower().startswith(("what", "how", "why", "when", "where", "who")):
            expansions.append(f"information about {query.lower()}")

        return [e for e in expansions if e != query][:n]

    def _llm_expand(self, query: str, n: int) -> List[str]:
        """Use LLM to generate query variations."""
        prompt = f"""Generate {n} alternative versions of this search query to improve document retrieval.
Each version should rephrase the same intent using different words.

Original: {query}

Return only the variations, one per line, no numbering or prefix."""

        response = self.llm_generate_fn(prompt)
        variations = [v.strip() for v in response.strip().split("\n") if v.strip()]
        return variations[:n]


class CrossEncoderReranker:
    """
    Reranks retrieved documents using a cross-encoder model.

    Cross-encoders jointly encode query + document for more accurate
    relevance scoring, at the cost of being slower than bi-encoders.
    """

    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        self.model_name = model_name
        self._model = None

    @property
    def model(self):
        if self._model is None:
            try:
                from sentence_transformers import CrossEncoder
                self._model = CrossEncoder(self.model_name)
                print(f"  Loaded cross-encoder: {self.model_name}")
            except ImportError:
                raise ImportError(
                    "sentence-transformers not installed. "
                    "Run: pip install sentence-transformers"
                )
        return self._model

    def rerank(
        self,
        query: str,
        documents: List[RetrievedDocument],
        top_k: Optional[int] = None,
    ) -> List[RetrievedDocument]:
        """
        Rerank documents using cross-encoder scoring.

        Args:
            query: Original query
            documents: Documents to rerank
            top_k: Number of top documents to return (None = all)

        Returns:
            Reranked list of RetrievedDocument objects
        """
        if not documents:
            return []

        # Prepare pairs
        pairs = [(query, doc.text) for doc in documents]

        # Get relevance scores
        scores = self.model.predict(pairs)

        # Update documents with new scores
        for doc, score in zip(documents, scores):
            doc.score = float(score)
            doc.retrieval_method = "cross-encoder"

        # Sort by score (descending)
        reranked = sorted(documents, key=lambda d: d.score, reverse=True)

        # Update rank
        for i, doc in enumerate(reranked):
            doc.rank = i + 1

        if top_k:
            reranked = reranked[:top_k]

        return reranked


class Retriever:
    """
    End-to-end retrieval pipeline.

    Pipeline:
    1. Query expansion (optional)
    2. Hybrid retrieval (semantic + keyword)
    3. Cross-encoder reranking
    4. Context window assembly
    5. Relevance scoring
    """

    def __init__(
        self,
        vector_store: Any,
        embedding_fn: Callable[[str], np.ndarray],
        expand_queries: bool = True,
        use_hybrid_search: bool = True,
        use_reranking: bool = True,
        num_expansions: int = 3,
        top_k_retrieval: int = 20,
        top_k_rerank: int = 10,
        min_relevance_score: float = 0.1,
    ):
        self.vector_store = vector_store
        self.embedding_fn = embedding_fn
        self.expand_queries = expand_queries
        self.use_hybrid_search = use_hybrid_search
        self.use_reranking = use_reranking
        self.top_k_retrieval = top_k_retrieval
        self.top_k_rerank = top_k_rerank
        self.min_relevance_score = min_relevance_score

        self.query_expander = QueryExpander()
        self.reranker = CrossEncoderReranker() if use_reranking else None

    def retrieve(
        self,
        query: str,
        filter_criteria: Optional[Dict[str, Any]] = None,
        return_all_metrics: bool = False,
    ) -> Dict[str, Any]:
        """
        Full retrieval pipeline.

        Args:
            query: User query
            filter_criteria: Optional metadata filters
            return_all_metrics: Include expanded queries and intermediate results

        Returns:
            Dict with 'results' (List[RetrievedDocument]) and optionally
            'expanded_queries', 'raw_results'
        """
        result = {"query": query}

        # Step 1: Query expansion
        if self.expand_queries:
            expanded_queries = self.query_expander.expand(query, num_expansions=self.num_expansions)
            if return_all_metrics:
                result["expanded_queries"] = expanded_queries
        else:
            expanded_queries = [query]

        # Step 2: Retrieve for each query variation
        all_results: Dict[str, RetrievedDocument] = {}

        for q in expanded_queries:
            if self.use_hybrid_search:
                search_results = self.vector_store.hybrid_search(
                    query_text=q,
                    embedding_fn=self.embedding_fn,
                    k=self.top_k_retrieval,
                    filter_criteria=filter_criteria,
                )
            else:
                search_results = self.vector_store.search_by_text(
                    query_text=q,
                    embedding_fn=self.embedding_fn,
                    k=self.top_k_retrieval,
                    filter_criteria=filter_criteria,
                )

            # Merge results across query variations
            for sr in search_results:
                doc = RetrievedDocument(
                    chunk_id=sr.id,
                    text=sr.text,
                    score=sr.score,
                    metadata=sr.metadata,
                    query=q,
                    retrieval_method="hybrid" if self.use_hybrid_search else "semantic",
                )
                # Keep max score across variations
                if sr.id not in all_results or doc.score > all_results[sr.id].score:
                    all_results[sr.id] = doc

        retrieved = list(all_results.values())

        if return_all_metrics:
            result["raw_results"] = retrieved

        # Step 3: Reranking with cross-encoder
        if self.use_reranking and self.reranker and retrieved:
            retrieved = self.reranker.rerank(query, retrieved, top_k=self.top_k_rerank)

        # Step 4: Filter by minimum relevance
        retrieved = [d for d in retrieved if d.score >= self.min_relevance_score]

        # Step 5: Update ranks
        for i, doc in enumerate(retrieved):
            doc.rank = i + 1

        result["results"] = retrieved
        result["num_results"] = len(retrieved)

        # Calculate relevance distribution
        if retrieved:
            scores = [d.score for d in retrieved]
            result["relevance_stats"] = {
                "max_score": max(scores),
                "min_score": min(scores),
                "mean_score": sum(scores) / len(scores),
            }

        return result

    def retrieve_and_format(
        self,
        query: str,
        filter_criteria: Optional[Dict[str, Any]] = None,
        max_tokens: int = 3000,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """
        Retrieve documents and format them for context injection.

        Returns:
            Tuple of (formatted_chunks, total_tokens)
        """
        retrieval_result = self.retrieve(query, filter_criteria)
        raw_chunks = retrieval_result["results"]

        # Format for prompt consumption
        formatted = []
        total_est_tokens = 0

        for doc in raw_chunks:
            chunk_dict = {
                "text": doc.text,
                "chunk_id": doc.chunk_id,
                "score": doc.score,
                "metadata": doc.metadata,
            }
            est_tokens = len(doc.text) // 4

            if total_est_tokens + est_tokens > max_tokens:
                break

            formatted.append(chunk_dict)
            total_est_tokens += est_tokens

        return formatted, total_est_tokens

    def get_relevance_feedback(
        self,
        query: str,
        documents: List[RetrievedDocument],
    ) -> Dict[str, float]:
        """
        Provide relevance feedback for each document.

        Returns a dict mapping chunk_id to relevance explanation.
        """
        feedback = {}
        for doc in documents:
            # Calculate keyword overlap
            query_terms = set(query.lower().split())
            doc_terms = set(doc.text.lower().split())
            overlap = len(query_terms & doc_terms)

            feedback[doc.chunk_id] = {
                "score": doc.score,
                "keyword_overlap": overlap,
                "retrieval_method": doc.retrieval_method,
                "rank": doc.rank,
            }
        return feedback
