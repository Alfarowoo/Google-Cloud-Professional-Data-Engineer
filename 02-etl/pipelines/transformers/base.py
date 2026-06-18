"""Base transformer interface for the ETL pipeline."""

from __future__ import annotations

from abc import ABC, abstractmethod

import polars as pl


class Transformer(ABC):
    """Abstract base class for all data transformers.

    Transformers take a validated DataFrame and return a transformed one.
    They are chained in the Transform stage of the pipeline.
    """

    @abstractmethod
    def transform(self, df: pl.DataFrame) -> pl.DataFrame:
        """Apply transformation(s) to the given DataFrame.

        Args:
            df: Input DataFrame (previously validated).

        Returns:
            Transformed DataFrame with the same or additional columns.
        """
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        """Short name for this transformer (e.g. 'cleaner', 'enricher')."""
        ...
