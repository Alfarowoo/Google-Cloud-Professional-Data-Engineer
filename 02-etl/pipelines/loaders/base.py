"""Base loader interface for the ETL pipeline."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import polars as pl


class Loader(ABC):
    """Abstract base class for all data loaders.

    Loaders take a transformed DataFrame and persist it to the target
    storage (Parquet files, BigQuery/SQLite, etc.).
    """

    @abstractmethod
    def load(self, df: pl.DataFrame, destination: str, **kwargs: Any) -> int:
        """Load the DataFrame to the target destination.

        Args:
            df: DataFrame to persist.
            destination: Target path, table name, or identifier.
            **kwargs: Additional loader-specific options.

        Returns:
            Number of records successfully loaded.
        """
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        """Short name for this loader (e.g. 'parquet', 'bigquery')."""
        ...
