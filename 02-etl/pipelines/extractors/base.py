"""Base extractor interface for the ETL pipeline."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Iterator

import polars as pl


class Extractor(ABC):
    """Abstract base class for all data extractors.

    Each extractor reads from a source (CSV, JSON, API) and yields
    Polars DataFrames in batches for downstream processing.
    """

    @abstractmethod
    def extract(self) -> Iterator[pl.DataFrame]:
        """Yield DataFrames from the source.

        Each yielded DataFrame represents a batch of records.
        Implementations should handle connection errors, retries,
        and encoding issues internally.
        """
        ...

    @property
    @abstractmethod
    def source_name(self) -> str:
        """Human-readable name of this source (e.g. 'csv', 'api-orders')."""
        ...

    @property
    def record_count(self) -> int:
        """Return total records extracted (call after extract completes)."""
        return getattr(self, "_record_count", 0)

    def validate_extracted(self, df: pl.DataFrame) -> pl.DataFrame:
        """Basic structural validation of extracted data.

        Ensures the DataFrame is non-empty (with a warning, not a hard error).
        Returns the validated DataFrame.
        """
        if df.height == 0:
            self.logger.warning("[%s] Extracted batch is empty", self.source_name)
        return df


class ExtractionError(Exception):
    """Raised when an extractor cannot read from its source."""

    def __init__(self, source: str, message: str, original: Exception | None = None) -> None:
        self.source = source
        super().__init__(f"[{source}] {message}")
        self.original = original
