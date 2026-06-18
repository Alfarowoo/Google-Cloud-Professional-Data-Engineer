"""
Chunking Strategies for Document Processing

Multiple strategies for splitting documents into chunks:
- FixedSizeChunker: Token-based with configurable overlap
- SemanticChunker: Respects paragraph and section boundaries
- RecursiveChunker: Falls back from section -> paragraph -> sentence
- HybridChunker: Combines semantic boundaries with size constraints
"""

import re
import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any


@dataclass
class Chunk:
    """Represents a single chunk of text with metadata."""
    text: str
    metadata: Dict[str, Any] = field(default_factory=dict)
    chunk_id: Optional[str] = None
    start_char: int = 0
    end_char: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "text": self.text,
            "metadata": self.metadata,
            "start_char": self.start_char,
            "end_char": self.end_char,
        }


class BaseChunker(ABC):
    """Abstract base class for all chunking strategies."""

    def __init__(self, chunk_size: int = 512, overlap: int = 128):
        self.chunk_size = chunk_size
        self.overlap = overlap

    @abstractmethod
    def chunk(self, text: str, metadata: Optional[Dict[str, Any]] = None) -> List[Chunk]:
        """Split text into chunks."""
        pass

    def _estimate_tokens(self, text: str) -> int:
        """Rough token estimation (4 chars ~= 1 token)."""
        return len(text) // 4

    def _add_chunk_metadata(
        self,
        chunks: List[Chunk],
        base_metadata: Optional[Dict[str, Any]],
        doc_index: int = 0,
    ) -> None:
        """Add standard metadata to each chunk."""
        num_chunks = len(chunks)
        for i, chunk in enumerate(chunks):
            chunk.chunk_id = f"chunk-{doc_index:04d}-{i:04d}"
            chunk.metadata["chunk_index"] = i
            chunk.metadata["total_chunks"] = num_chunks
            chunk.metadata["chunk_position"] = f"{i + 1}/{num_chunks}"
            if base_metadata:
                chunk.metadata.update(base_metadata)


class FixedSizeChunker(BaseChunker):
    """
    Token-based chunking with configurable overlap.

    Splits text into fixed-size chunks based on estimated token count.
    Uses sliding window with configurable overlap between consecutive chunks.
    Best for: Simple, uniform splitting when structure is not critical.
    """

    def __init__(self, chunk_size: int = 512, overlap: int = 128):
        super().__init__(chunk_size, overlap)
        if overlap >= chunk_size:
            raise ValueError("Overlap must be less than chunk_size")

    def chunk(self, text: str, metadata: Optional[Dict[str, Any]] = None) -> List[Chunk]:
        if not text or not text.strip():
            return []

        words = text.split()
        chunks_text = []
        start = 0

        while start < len(words):
            # Calculate end position
            end = min(start + self.chunk_size, len(words))
            chunk_text = " ".join(words[start:end])
            chunks_text.append(chunk_text)

            # If we've reached the end, break
            if end >= len(words):
                break

            # Move start position by step (chunk_size - overlap)
            step = max(1, self.chunk_size - self.overlap)
            start += step

        # Calculate char positions and build Chunk objects
        chunks = []
        char_pos = 0
        for i, chunk_text in enumerate(chunks_text):
            # Find the actual start position in the original text
            actual_start = text.find(chunk_text[:50], char_pos)
            if actual_start == -1:
                actual_start = char_pos
            actual_end = actual_start + len(chunk_text)

            chunk = Chunk(
                text=chunk_text,
                start_char=actual_start,
                end_char=actual_end,
            )
            chunks.append(chunk)
            char_pos = actual_end - (len(chunk_text) // 2)  # approximate next search start

        self._add_chunk_metadata(chunks, metadata)
        return chunks


class SemanticChunker(BaseChunker):
    """
    Respects paragraph and section boundaries.

    Splits text at natural break points like double newlines (paragraphs)
    and section headers. Merges small paragraphs to meet minimum size.
    Best for: Well-structured documents with clear paragraph/section boundaries.
    """

    # Common markdown section header patterns
    SECTION_HEADER_RE = re.compile(
        r'^#{1,6}\s+.*$|^[A-Z][A-Z\s]{2,}$|^\d+\.\s+.*$',
        re.MULTILINE
    )

    def __init__(
        self,
        chunk_size: int = 512,
        overlap: int = 128,
        min_chunk_size: int = 100,
    ):
        super().__init__(chunk_size, overlap)
        self.min_chunk_size = min_chunk_size

    def chunk(self, text: str, metadata: Optional[Dict[str, Any]] = None) -> List[Chunk]:
        if not text or not text.strip():
            return []

        # Split into semantic units (paragraphs)
        raw_paragraphs = re.split(r'\n\s*\n', text)
        paragraphs = [p.strip() for p in raw_paragraphs if p.strip()]

        # Identify section headers
        semantic_units = []
        current_unit = ""
        current_is_header = False

        for para in paragraphs:
            is_header = bool(self.SECTION_HEADER_RE.match(para))

            if is_header:
                # Save current accumulated unit
                if current_unit.strip():
                    semantic_units.append(current_unit.strip())
                current_unit = para + "\n"
                current_is_header = True
            elif current_is_header:
                # Content following a header
                current_unit += para
                current_is_header = False
            else:
                # Check if adding would exceed chunk size
                if self._estimate_tokens(current_unit + para) > self.chunk_size and current_unit.strip():
                    semantic_units.append(current_unit.strip())
                    current_unit = para
                else:
                    current_unit += "\n\n" + para

        # Don't forget the last unit
        if current_unit.strip():
            semantic_units.append(current_unit.strip())

        # Merge small units
        merged_units = self._merge_small_units(semantic_units)

        # Build Chunk objects
        chunks = []
        char_offset = 0
        for i, unit_text in enumerate(merged_units):
            actual_start = text.find(unit_text[:80], char_offset)
            if actual_start == -1:
                actual_start = char_offset
            actual_end = actual_start + len(unit_text)

            chunk = Chunk(
                text=unit_text,
                start_char=actual_start,
                end_char=actual_end,
            )
            chunks.append(chunk)
            char_offset = actual_end

        self._add_chunk_metadata(chunks, metadata)
        return chunks

    def _merge_small_units(self, units: List[str]) -> List[str]:
        """Merge units smaller than min_chunk_size with neighbors."""
        if len(units) <= 1:
            return units

        merged = []
        i = 0
        while i < len(units):
            if self._estimate_tokens(units[i]) < self.min_chunk_size and i + 1 < len(units):
                # Merge with next unit
                merged.append(units[i] + "\n\n" + units[i + 1])
                i += 2
            else:
                merged.append(units[i])
                i += 1
        return merged


class RecursiveChunker(BaseChunker):
    """
    Falls back from section -> paragraph -> sentence.

    Starts with the largest boundary (sections) and progressively
    falls back to smaller boundaries (paragraphs, then sentences)
    when chunks exceed the size limit.
    Best for: Variable-length content where you want maximum semantic coherence.
    """

    def __init__(self, chunk_size: int = 512, overlap: int = 128):
        super().__init__(chunk_size, overlap)
        self.separators = [
            r'\n#{1,6}\s+',      # Section headers
            r'\n\s*\n',           # Paragraph breaks
            r'(?<=[.!?])\s+',     # Sentence boundaries
            r',\s+',              # Clause boundaries
        ]

    def chunk(self, text: str, metadata: Optional[Dict[str, Any]] = None) -> List[Chunk]:
        if not text or not text.strip():
            return []

        chunks_text = self._recursive_split(text, 0)
        chunks = []

        char_pos = 0
        for i, chunk_text in enumerate(chunks_text):
            actual_start = text.find(chunk_text[:60], char_pos)
            if actual_start == -1:
                actual_start = char_pos
            actual_end = actual_start + len(chunk_text)

            chunk = Chunk(
                text=chunk_text,
                start_char=actual_start,
                end_char=actual_end,
            )
            chunks.append(chunk)
            char_pos = actual_end

        self._add_chunk_metadata(chunks, metadata)
        return chunks

    def _recursive_split(self, text: str, separator_idx: int) -> List[str]:
        """Recursively split text using progressively finer separators."""
        if separator_idx >= len(self.separators):
            # Fallback: split by words if we can't split further
            return self._split_by_words(text)

        separator = self.separators[separator_idx]
        parts = re.split(separator, text)
        parts = [p.strip() for p in parts if p.strip()]

        # If splitting didn't help, try next separator
        if len(parts) <= 1:
            return self._recursive_split(text, separator_idx + 1)

        # Check each part and recursively split oversized ones
        result = []
        current_chunk = ""

        for part in parts:
            part_tokens = self._estimate_tokens(part)

            if part_tokens > self.chunk_size:
                # Part is still too big - flush current and recurse
                if current_chunk.strip():
                    result.append(current_chunk.strip())
                    current_chunk = ""
                result.extend(self._recursive_split(part, separator_idx + 1))
            elif self._estimate_tokens(current_chunk + "\n\n" + part) > self.chunk_size:
                # Adding would exceed limit - flush current, start new
                if current_chunk.strip():
                    result.append(current_chunk.strip())
                current_chunk = part
            else:
                # Can safely add
                if current_chunk:
                    current_chunk += "\n\n" + part
                else:
                    current_chunk = part

        if current_chunk.strip():
            result.append(current_chunk.strip())

        return result

    def _split_by_words(self, text: str) -> List[str]:
        """Final fallback: split by word count."""
        words = text.split()
        chunks = []
        for i in range(0, len(words), self.chunk_size):
            chunk = " ".join(words[i:i + self.chunk_size])
            chunks.append(chunk)
        return chunks


class HybridChunker(BaseChunker):
    """
    Combines semantic boundaries with size constraints.

    Uses semantic boundaries (headers, paragraphs) as preferred split points
    but enforces hard size limits. If a semantic unit exceeds max_size,
    it falls back to fixed-size splitting within that unit.
    Best for: Production systems needing both semantic coherence and size guarantees.
    """

    def __init__(
        self,
        chunk_size: int = 512,
        overlap: int = 128,
        max_chunk_size: int = 1024,
    ):
        super().__init__(chunk_size, overlap)
        self.max_chunk_size = max_chunk_size
        self.semantic_chunker = SemanticChunker(chunk_size, overlap)
        self.fixed_chunker = FixedSizeChunker(chunk_size, overlap)

    def chunk(self, text: str, metadata: Optional[Dict[str, Any]] = None) -> List[Chunk]:
        if not text or not text.strip():
            return []

        # First pass: split semantically
        semantic_chunks = self.semantic_chunker.chunk(text, metadata)

        # Second pass: enforce size constraints
        final_chunks = []
        for chunk in semantic_chunks:
            token_count = self._estimate_tokens(chunk.text)
            if token_count > self.max_chunk_size:
                # Fall back to fixed-size for oversized chunks
                sub_chunks = self.fixed_chunker.chunk(chunk.text)
                for sub_chunk in sub_chunks:
                    sub_chunk.metadata.update(chunk.metadata)
                    sub_chunk.metadata["hybrid_parent"] = chunk.chunk_id
                final_chunks.extend(sub_chunks)
            else:
                final_chunks.append(chunk)

        # Renumber chunks
        for i, chunk in enumerate(final_chunks):
            chunk.chunk_id = f"hybrid-{i:04d}"
            chunk.metadata["chunk_index"] = i
            chunk.metadata["total_chunks"] = len(final_chunks)

        return final_chunks


def get_chunker(strategy: str, **kwargs) -> BaseChunker:
    """Factory function to get a chunker by strategy name."""
    strategy_map = {
        "fixed": FixedSizeChunker,
        "semantic": SemanticChunker,
        "recursive": RecursiveChunker,
        "hybrid": HybridChunker,
    }
    chunker_cls = strategy_map.get(strategy.lower())
    if chunker_cls is None:
        raise ValueError(
            f"Unknown chunking strategy: {strategy}. "
            f"Available: {list(strategy_map.keys())}"
        )
    return chunker_cls(**kwargs)
