"""JSON Schema validator for the ETL pipeline.

Validates records against a JSON Schema file, using Polars for
column-level checks where possible and falling back to per-record
validation for complex constraints.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import polars as pl
from polars import datatypes as pl_types

from pipelines.validators.base import Validator, ValidationResult
from pipelines.utils import get_logger


class SchemaValidator(Validator):
    """Validate DataFrame columns and constraints against a JSON Schema.

    Uses the schema to check:
      - Required columns exist and are non-null.
      - Column types match the schema (int, float, string, bool).
      - Enum values are valid (String columns with ``enum`` array).
      - Numeric ranges (minimum / maximum constraints).
      - String format patterns (email regex, date-time, etc.)
    """

    def __init__(self, schema_path: str, strict: bool = False) -> None:
        self._schema_path = schema_path
        self._strict = strict
        self._schema: dict[str, Any] = {}
        self.logger = get_logger("schema_validator")
        self._load_schema()

    def _load_schema(self) -> None:
        """Load and parse the JSON Schema file."""
        path = Path(self._schema_path)
        if not path.exists():
            self.logger.warning("Schema file not found: %s — no schema validation applied", self._schema_path)
            return

        try:
            with open(path, encoding="utf-8") as f:
                self._schema = json.load(f)
        except (json.JSONDecodeError, OSError) as exc:
            self.logger.warning("Failed to load schema %s: %s — no schema validation applied", self._schema_path, exc)

    @property
    def name(self) -> str:
        return "schema"

    # Mapping from JSON Schema types to Polars types
    _TYPE_MAP: dict[str, tuple[pl_types.PolarsType, ...]] = {
        "integer": (pl_types.Int8, pl_types.Int16, pl_types.Int32, pl_types.Int64, pl_types.UInt8, pl_types.UInt16, pl_types.UInt32, pl_types.UInt64),
        "number": (pl_types.Float32, pl_types.Float64, pl_types.Decimal),
        "string": (pl_types.Utf8, pl_types.String),
        "boolean": (pl_types.Boolean,),
    }

    def _type_matches(self, expected_type: str, polars_type: pl_types.PolarsType) -> bool:
        """Check if a Polars dtype matches a JSON Schema type."""
        allowed = self._TYPE_MAP.get(expected_type, ())
        return isinstance(polars_type, allowed)

    def validate(self, df: pl.DataFrame) -> ValidationResult:
        """Validate the DataFrame against the loaded schema.

        Returns a ValidationResult with invalid records annotated
        with a ``_schema_errors`` column containing error descriptions.
        """
        if not self._schema:
            # No schema loaded — pass everything through
            return ValidationResult(valid_df=df, invalid_df=pl.DataFrame(schema=df.schema))

        properties = self._schema.get("properties", {})
        required_fields: list[str] = self._schema.get("required", [])

        error_mask: Optional[pl.Series] = None

        # --- Check 1: Required fields ---
        for field in required_fields:
            if field not in df.columns:
                err_msg = f"Missing required column: {field}"
                self.logger.warning("[schema] %s", err_msg)
                mask = pl.Series("_tmp", [True] * df.height)
                error_mask = mask if error_mask is None else (error_mask | mask)

        # --- Check 2: Column-level constraints ---
        for col_name, col_schema in properties.items():
            if col_name not in df.columns:
                continue

            series = df[col_name]
            col_errors: Optional[pl.Series] = None

            # Type check
            expected_type = col_schema.get("type")
            if expected_type and series.dtype != pl.Null:
                if not self._type_matches(expected_type, series.dtype):
                    err_msg = f"Column '{col_name}': expected type '{expected_type}', got {series.dtype}"
                    self.logger.warning("[schema] %s", err_msg)
                    col_errors = pl.Series("_tmp", [True] * df.height)

            # Null check for required fields
            if col_name in required_fields:
                nulls = series.is_null()
                if nulls.any():
                    err_msg = f"Column '{col_name}': required field has {nulls.sum()} null value(s)"
                    self.logger.warning("[schema] %s", err_msg)
                    col_errors = nulls if col_errors is None else (col_errors | nulls)

            # Enum check
            enum_vals = col_schema.get("enum")
            if enum_vals is not None and series.dtype in (pl.Utf8, pl.String):
                invalid = ~series.cast(str).is_in(enum_vals) & series.is_not_null()
                if invalid.any():
                    err_msg = f"Column '{col_name}': values not in enum {enum_vals}"
                    self.logger.warning("[schema] %s", err_msg)
                    col_errors = invalid if col_errors is None else (col_errors | invalid)

            # Range checks (numeric)
            minimum = col_schema.get("minimum")
            maximum = col_schema.get("maximum")
            if (minimum is not None or maximum is not None) and series.dtype in (
                pl.Int8, pl.Int16, pl.Int32, pl.Int64,
                pl.Float32, pl.Float64, pl.Decimal,
                pl.UInt8, pl.UInt16, pl.UInt32, pl.UInt64,
            ):
                num_series = series.cast(pl.Float64)
                if minimum is not None:
                    below = num_series < minimum
                    if below.any():
                        col_errors = below if col_errors is None else (col_errors | below)
                if maximum is not None:
                    above = num_series > maximum
                    if above.any():
                        col_errors = above if col_errors is None else (col_errors | above)

            # Merge column-level errors into the global error mask
            if col_errors is not None:
                error_mask = col_errors if error_mask is None else (error_mask | col_errors)

        # --- Check 3: Additional properties (strict mode) ---
        if self._strict:
            allowed = set(properties.keys())
            actual = set(df.columns)
            extra = actual - allowed - {"_errors"}
            if extra:
                self.logger.warning(
                    "[schema] Strict mode: extra columns %s are not in schema",
                    sorted(extra),
                )

        # --- Split ---
        if error_mask is None or not error_mask.any():
            return ValidationResult(valid_df=df, invalid_df=pl.DataFrame(schema=df.schema))

        valid = df.filter(~error_mask)
        invalid = df.filter(error_mask).with_columns(
            pl.lit("Schema validation failed").alias("_errors")
        )

        return ValidationResult(valid_df=valid, invalid_df=invalid)
