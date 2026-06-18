"""
Response Generator

Handles response generation with:
- Prompt templates for different query types
- Context window management (max tokens, truncation strategy)
- Citation tracking (which chunk -> which answer sentence)
- Response formatting (markdown, bullet points, tables)
- Confidence scoring

Uses Hugging Face transformers as the local LLM backend,
mirroring GCP Vertex AI's text generation.
"""

import re
import textwrap
from typing import List, Optional, Dict, Any, Callable, Tuple
from dataclasses import dataclass, field


@dataclass
class Citation:
    """Represents a citation linking a response part to a source."""
    chunk_id: str
    source_file: str
    text_snippet: str
    relevance_score: float = 0.0


@dataclass
class GeneratedResponse:
    """Complete generated response with citations and metadata."""
    answer: str
    query: str
    prompt_template: str
    citations: List[Citation] = field(default_factory=list)
    confidence_score: float = 1.0
    total_tokens_used: int = 0
    truncated: bool = False
    model_name: str = "local"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "answer": self.answer,
            "query": self.query,
            "citations": [
                {
                    "source_file": c.source_file,
                    "text_snippet": c.text_snippet[:200] + "..." if len(c.text_snippet) > 200 else c.text_snippet,
                    "relevance_score": c.relevance_score,
                }
                for c in self.citations
            ],
            "confidence_score": self.confidence_score,
            "total_tokens_used": self.total_tokens_used,
            "truncated": self.truncated,
            "model": self.model_name,
        }


class ContextManager:
    """
    Manages context window for LLM generation.

    Handles:
    - Token counting and limits
    - Truncation strategies (head, tail, sliding window)
    - Context prioritization (highest relevance first)
    """

    def __init__(self, max_tokens: int = 4096, reserved_tokens: int = 1024):
        """
        Args:
            max_tokens: Maximum total tokens for the model
            reserved_tokens: Tokens reserved for the response
        """
        self.max_tokens = max_tokens
        self.reserved_tokens = reserved_tokens

    @property
    def available_context_tokens(self) -> int:
        """Tokens available for context (total - reserved)."""
        return self.max_tokens - self.reserved_tokens

    def estimate_tokens(self, text: str) -> int:
        """Rough token estimation (4 chars ~= 1 token)."""
        return len(text) // 4

    def truncate_context(
        self,
        chunks: List[Dict[str, Any]],
        system_prompt: str,
        user_prompt: str,
    ) -> Tuple[List[Dict[str, Any]], int, bool]:
        """
        Truncate context to fit within token limits.

        Priority: highest relevance chunks kept, lowest dropped.

        Args:
            chunks: Ordered list of chunk dicts (highest relevance first)
            system_prompt: System prompt text
            user_prompt: User prompt template with context placeholder

        Returns:
            Tuple of (truncated_chunks, total_tokens, was_truncated)
        """
        # Estimate base token usage
        base_tokens = (
            self.estimate_tokens(system_prompt)
            + self.estimate_tokens(user_prompt)
        )

        # Add estimated overhead for formatting
        base_tokens += 100

        available = self.available_context_tokens - base_tokens
        was_truncated = False
        kept_chunks = []
        total_context_tokens = 0

        for chunk in chunks:
            chunk_tokens = self.estimate_tokens(chunk.get("text", ""))
            if total_context_tokens + chunk_tokens <= available:
                kept_chunks.append(chunk)
                total_context_tokens += chunk_tokens
            else:
                was_truncated = True
                break

        return kept_chunks, base_tokens + total_context_tokens, was_truncated


class Generator:
    """
    Response generator using local LLM.

    Supports:
    - Multiple prompt templates (qa, summarize, compare, analytical, sql)
    - Context window management
    - Citation extraction from responses
    - Confidence scoring
    - Response formatting

    Mirrors GCP Vertex AI text generation (text-bison, Gemini).
    """

    def __init__(
        self,
        model_name: str = "TinyLlama/TinyLlama-1.1B-Chat-v1.0",
        max_tokens: int = 4096,
        temperature: float = 0.3,
        use_local_llm: bool = True,
    ):
        self.model_name = model_name
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.use_local_llm = use_local_llm
        self._model = None
        self._tokenizer = None
        self.context_manager = ContextManager(max_tokens=max_tokens)

    @property
    def model_and_tokenizer(self):
        """Lazy-load HuggingFace model and tokenizer."""
        if self._model is None:
            try:
                from transformers import AutoModelForCausalLM, AutoTokenizer
                print(f"  Loading model: {self.model_name}")
                self._tokenizer = AutoTokenizer.from_pretrained(self.model_name)
                self._model = AutoModelForCausalLM.from_pretrained(
                    self.model_name,
                    device_map="auto",
                    torch_dtype="auto",
                )
                print(f"  Model loaded successfully")
            except ImportError:
                raise ImportError(
                    "transformers not installed. "
                    "Run: pip install transformers torch"
                )
        return self._model, self._tokenizer

    def generate(
        self,
        prompt: str,
        query: str,
        chunks: List[Dict[str, Any]],
        template_name: str = "qa",
    ) -> GeneratedResponse:
        """
        Generate a response with citations.

        Args:
            prompt: The fully formatted prompt
            query: Original user query
            chunks: Retrieved chunks (for citation tracking)
            template_name: Name of the prompt template used

        Returns:
            GeneratedResponse with answer and citations
        """
        if self.use_local_llm:
            answer = self._generate_local(prompt)
        else:
            # Fallback: return a template-based response
            answer = self._generate_fallback(query, chunks)

        # Extract citations from the answer
        citations = self._extract_citations(answer, chunks)

        # Calculate confidence score
        confidence = self._calculate_confidence(answer, chunks, query)

        # Estimate tokens
        total_tokens = len(prompt.split()) + len(answer.split())

        return GeneratedResponse(
            answer=answer,
            query=query,
            prompt_template=template_name,
            citations=citations,
            confidence_score=confidence,
            total_tokens_used=total_tokens,
            truncated=False,
            model_name=self.model_name if self.use_local_llm else "fallback",
        )

    def _generate_local(self, prompt: str) -> str:
        """Generate response using local HuggingFace model."""
        model, tokenizer = self.model_and_tokenizer

        inputs = tokenizer(prompt, return_tensors="pt", truncation=True, max_length=self.max_tokens)

        outputs = model.generate(
            **inputs,
            max_new_tokens=512,
            temperature=self.temperature,
            do_sample=True,
            top_p=0.95,
            pad_token_id=tokenizer.eos_token_id,
        )

        response = tokenizer.decode(outputs[0], skip_special_tokens=True)

        # Remove the input prompt from the response
        response = response[len(prompt):].strip()

        return response

    def _generate_fallback(self, query: str, chunks: List[Dict[str, Any]]) -> str:
        """Fallback template-based response when no local LLM is available."""
        if not chunks:
            return "I cannot answer this question based on the available documents. The retrieved context did not contain relevant information."

        # Build a simple template-based answer
        answer_parts = [f"Based on the provided documents, here is what I found regarding: {query}\n"]

        for i, chunk in enumerate(chunks, 1):
            source = chunk.get("metadata", {}).get("filename", "Unknown")
            text = chunk.get("text", "")

            # Extract first meaningful sentence
            first_sentence = text.split(".")[0].strip() if text else ""

            if first_sentence:
                answer_parts.append(f"- According to [{i}] ({source}): {first_sentence}.")

        answer_parts.append(f"\n\n*This response was generated using {len(chunks)} context passages. "
                          f"Install a local LLM (transformers + torch) for full generative responses.*")

        return "\n".join(answer_parts)

    def _extract_citations(
        self,
        answer: str,
        chunks: List[Dict[str, Any]],
    ) -> List[Citation]:
        """
        Extract citations from the generated answer.

        Looks for [N] patterns and maps them back to source chunks.
        """
        citations = []
        citation_refs = set(re.findall(r'\[(\d+)\]', answer))

        for ref in citation_refs:
            idx = int(ref) - 1
            if 0 <= idx < len(chunks):
                chunk = chunks[idx]
                metadata = chunk.get("metadata", {})
                citation = Citation(
                    chunk_id=chunk.get("chunk_id", f"chunk-{idx}"),
                    source_file=metadata.get("filename", "Unknown"),
                    text_snippet=chunk.get("text", "")[:200],
                    relevance_score=chunk.get("score", 0.0),
                )
                citations.append(citation)

        return citations

    def _calculate_confidence(
        self,
        answer: str,
        chunks: List[Dict[str, Any]],
        query: str,
    ) -> float:
        """
        Calculate confidence score for the generated response.

        Factors:
        - Number of citations used (more = higher confidence)
        - Relevance scores of cited chunks
        - Answer length relative to query
        - Presence of uncertainty markers
        """
        score = 0.5  # Default baseline

        # Factor 1: Citations present
        citations = self._extract_citations(answer, chunks)
        if citations:
            score += 0.15
            # Average relevance of cited chunks
            avg_relevance = sum(c.relevance_score for c in citations) / len(citations)
            score += avg_relevance * 0.15

        # Factor 2: Answer is substantive
        answer_words = len(answer.split())
        query_words = len(query.split())
        if answer_words > query_words * 2:
            score += 0.1

        # Factor 3: Check for uncertainty markers (reduce confidence)
        uncertainty_markers = [
            "i'm not sure", "i don't know", "cannot answer",
            "not enough information", "insufficient context",
            "no information", "does not contain",
        ]
        answer_lower = answer.lower()
        for marker in uncertainty_markers:
            if marker in answer_lower:
                score -= 0.15
                break

        return max(0.0, min(1.0, score))

    def format_response(
        self,
        response: GeneratedResponse,
        format_type: str = "markdown",
    ) -> str:
        """
        Format the response for display.

        Args:
            response: GeneratedResponse to format
            format_type: 'markdown', 'html', or 'plain'

        Returns:
            Formatted response string
        """
        if format_type == "plain":
            return self._format_plain(response)
        elif format_type == "html":
            return self._format_html(response)
        else:
            return self._format_markdown(response)

    def _format_markdown(self, response: GeneratedResponse) -> str:
        """Format response as markdown."""
        parts = [response.answer]

        if response.citations:
            parts.append("\n---\n### Citations")
            for i, citation in enumerate(response.citations, 1):
                parts.append(
                    f"- **[{i}]** {citation.source_file}: "
                    f"\"{citation.text_snippet[:100]}...\""
                )

        parts.append(f"\n*Confidence: {response.confidence_score:.0%}*")
        return "\n".join(parts)

    def _format_plain(self, response: GeneratedResponse) -> str:
        """Format response as plain text."""
        parts = [response.answer]

        if response.citations:
            parts.append("\n\nSources:")
            for i, citation in enumerate(response.citations, 1):
                parts.append(f"  [{i}] {citation.source_file}")

        return "\n".join(parts)

    def _format_html(self, response: GeneratedResponse) -> str:
        """Format response as HTML."""
        parts = [f"<div class='response'><p>{response.answer}</p>"]

        if response.citations:
            parts.append("<ol class='citations'>")
            for citation in response.citations:
                parts.append(
                    f"<li><em>{citation.source_file}</em></li>"
                )
            parts.append("</ol>")

        parts.append(f"<p class='confidence'>Confidence: {response.confidence_score:.0%}</p>")
        parts.append("</div>")
        return "\n".join(parts)
