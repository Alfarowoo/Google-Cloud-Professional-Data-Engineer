"""Base validator interface for the ETL pipeline."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import polars as pl


class ValidationResult:
    """Result of a validation pass.

    Attributes:
        is_valid: True if all records passed validation.
        valid_df: DataFrame containing only valid records.
        invalid_df: DataFrame containing failed records, with an added
            ``_errors`` column describing the failure.
    """

    def __init__(
        self,
        valid_df: pl.DataFrame,
        invalid_df: pl.DataFrame,
        errors: list[dict[str, Any]] | None = None,
    ) -> None:
        self.valid_df = valid_df
        self.invalid_df = invalid_df
        self.errors = errors or []

    @property
    def is_valid(self) -> bool:
        return self.invalid_df.height == 0

    @property
    def valid_count(self) -> int:
        return self.valid_df.height

    @property
    def invalid_count(self) -> int:
        return self.invalid_df.height

    def merge(self, other: "ValidationResult") -> "ValidationResult":
        """Merge two validation results (concatenate valid/invalid)."""
        valid = pl.concat([self.valid_df, other.valid_df]) if self.valid_df.height > 0 or other.valid_df.height > 0 else self.valid_df
        invalid = pl.concat([self.invalid_df, other.invalid_df]) if self.invalid_df.height > 0 or other.invalid_df.height > 0 else self.invalid_df
        return ValidationResult(
            valid_df=valid,
            invalid_df=invalid,
            errors=self.errors + other.errors,
        )


class Validator(ABC):
    """Abstract base class for all validators.

    Validators inspect a DataFrame and split it into valid and invalid
    partitions, annotating invalid records with error information.
    """

    @abstractmethod
    def validate(self, df: pl.DataFrame) -> ValidationResult:
        """Validate the given DataFrame.

        Args:
            df: DataFrame to validate.

        Returns:
            A ValidationResult with valid/invalid splits.
        """
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        """Short name for this validator (e.g. 'schema', 'business', 'quality')."""
        ...
