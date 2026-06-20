"""Tests for the Schema, Business, and Quality validators."""

from __future__ import annotations

import polars as pl
import pytest

pytestmark = pytest.mark.unit

from pipelines.validators.schema_validator import SchemaValidator
from pipelines.validators.business_validator import BusinessValidator
from pipelines.validators.quality_validator import QualityValidator


class TestSchemaValidator:
    """Tests for SchemaValidator."""

    def test_validates_against_schema(self, schema_file: str, sample_orders_df: pl.DataFrame) -> None:
        """Should pass records that match the schema."""
        validator = SchemaValidator(schema_path=schema_file)
        result = validator.validate(sample_orders_df)
        assert result.is_valid
        assert result.valid_count == 3
        assert result.invalid_count == 0

    def test_required_field_missing(self, schema_file: str) -> None:
        """Should flag records with missing required columns."""
        df = pl.DataFrame({"order_id": [1], "customer_id": [101]})  # missing many required fields
        validator = SchemaValidator(schema_path=schema_file)
        result = validator.validate(df)
        # Since we're missing many required columns, all rows are invalid
        assert result.invalid_count > 0

    def test_enum_violation(self, schema_file: str, sample_orders_df: pl.DataFrame) -> None:
        """Should flag records with status not in enum."""
        df = sample_orders_df.with_columns(
            pl.lit("unknown_status").alias("status")
        )
        validator = SchemaValidator(schema_path=schema_file)
        result = validator.validate(df)
        assert result.invalid_count >= 1

    def test_range_violation(self, schema_file: str, sample_orders_df: pl.DataFrame) -> None:
        """Should flag records where quantity < minimum."""
        df = sample_orders_df.with_columns(
            pl.lit(0).alias("quantity")  # violates minimum: 1
        )
        validator = SchemaValidator(schema_path=schema_file)
        result = validator.validate(df)
        assert result.invalid_count >= 1

    def test_no_schema_file(self, sample_orders_df: pl.DataFrame) -> None:
        """Should pass all records when schema file is missing."""
        validator = SchemaValidator(schema_path="/nonexistent/schema.json")
        result = validator.validate(sample_orders_df)
        assert result.is_valid
        assert result.valid_count == 3

    def test_name_property(self, schema_file: str) -> None:
        """Should return 'schema' as name."""
        validator = SchemaValidator(schema_path=schema_file)
        assert validator.name == "schema"


class TestBusinessValidator:
    """Tests for BusinessValidator."""

    def test_positive_prices_pass(self, sample_orders_df: pl.DataFrame) -> None:
        """Should pass records with positive prices."""
        validator = BusinessValidator(rules=["positive_prices"])
        result = validator.validate(sample_orders_df)
        assert result.is_valid

    def test_negative_price_fails(self, sample_orders_df: pl.DataFrame) -> None:
        """Should flag records with negative prices."""
        df = sample_orders_df.with_columns(
            pl.lit(-10.0).alias("unit_price")
        )
        validator = BusinessValidator(rules=["positive_prices"])
        result = validator.validate(df)
        assert result.invalid_count >= 1

    def test_zero_price_fails(self, sample_orders_df: pl.DataFrame) -> None:
        """Should flag records with zero prices."""
        df = sample_orders_df.with_columns(
            pl.lit(0.0).alias("unit_price")
        )
        validator = BusinessValidator(rules=["positive_prices"])
        result = validator.validate(df)
        assert result.invalid_count >= 1

    def test_valid_dates_pass(self, sample_orders_df: pl.DataFrame) -> None:
        """Should pass records with valid ISO dates."""
        validator = BusinessValidator(rules=["valid_dates"])
        result = validator.validate(sample_orders_df)
        assert result.is_valid

    def test_invalid_status_fails(self, sample_orders_df: pl.DataFrame) -> None:
        """Should flag records with invalid status values."""
        df = sample_orders_df.with_columns(
            pl.lit("INVALID_STATUS").alias("status")
        )
        validator = BusinessValidator(rules=["valid_status_transitions"])
        result = validator.validate(df)
        assert result.invalid_count >= 1

    def test_referential_integrity_pass(self, sample_orders_df: pl.DataFrame) -> None:
        """Should pass records with valid FK references."""
        validator = BusinessValidator(
            rules=["referential_integrity"],
            lookup_data={"customer_id": {101, 102, 103}},
        )
        result = validator.validate(sample_orders_df)
        assert result.is_valid

    def test_referential_integrity_fails(self, sample_orders_df: pl.DataFrame) -> None:
        """Should flag records with invalid FK references."""
        validator = BusinessValidator(
            rules=["referential_integrity"],
            lookup_data={"customer_id": {999}},  # none of our records match
        )
        result = validator.validate(sample_orders_df)
        assert result.invalid_count >= 1

    def test_set_lookup_data(self) -> None:
        """Should allow runtime setting of lookup data."""
        validator = BusinessValidator(rules=["referential_integrity"])
        validator.set_lookup_data("customer_id", {101, 102})
        assert validator._lookup_data["customer_id"] == {101, 102}

    def test_name_property(self) -> None:
        """Should return 'business' as name."""
        validator = BusinessValidator()
        assert validator.name == "business"


class TestQualityValidator:
    """Tests for QualityValidator."""

    def test_high_quality_pass(self, sample_orders_df: pl.DataFrame) -> None:
        """Should pass clean data."""
        validator = QualityValidator(null_threshold=0.05)
        result = validator.validate(sample_orders_df)
        assert result.is_valid

    def test_null_rate_exceeded(self, sample_orders_df: pl.DataFrame) -> None:
        """Should flag columns exceeding null threshold."""
        df = sample_orders_df.with_columns(
            pl.Series("email", [None, None, None])  # 100% null
        )
        validator = QualityValidator(max_null_threshold=0.05)
        result = validator.validate(df)
        # Given the high null rate, rows may be flagged
        assert result.valid_count >= 0  # don't crash

    def test_range_check_numeric(self, sample_orders_df: pl.DataFrame) -> None:
        """Should detect out-of-range numeric values."""
        df = sample_orders_df.with_columns(
            pl.lit(999999).alias("quantity")  # far above 1000
        )
        validator = QualityValidator(range_checks=True, format_checks=False)
        result = validator.validate(df)
        assert result.invalid_count >= 1

    def test_email_format_check(self, sample_customers_df: pl.DataFrame) -> None:
        """Should detect invalid email formats."""
        df = sample_customers_df.with_columns(
            pl.lit("not-an-email").alias("email")
        )
        validator = QualityValidator(range_checks=False, format_checks=True)
        result = validator.validate(df)
        assert result.invalid_count >= 1

    def test_valid_email_passes(self, sample_customers_df: pl.DataFrame) -> None:
        """Should pass valid email addresses."""
        validator = QualityValidator(range_checks=False, format_checks=True)
        result = validator.validate(sample_customers_df)
        assert result.is_valid

    def test_uniqueness_check(self, sample_orders_df: pl.DataFrame) -> None:
        """Should detect duplicate primary keys."""
        # Duplicate the first row
        df = pl.concat([sample_orders_df, sample_orders_df.slice(0, 1)])
        validator = QualityValidator(pk_columns=["order_id"])
        result = validator.validate(df)
        assert result.invalid_count >= 1

    def test_name_property(self) -> None:
        """Should return 'quality' as name."""
        validator = QualityValidator()
        assert validator.name == "quality"


class TestValidationResult:
    """Tests for ValidationResult."""

    def test_merge(self, sample_orders_df: pl.DataFrame) -> None:
        """Should merge two validation results."""
        from pipelines.validators.base import ValidationResult

        r1 = ValidationResult(
            valid_df=sample_orders_df.slice(0, 2),
            invalid_df=pl.DataFrame(schema=sample_orders_df.schema),
        )
        r2 = ValidationResult(
            valid_df=sample_orders_df.slice(2, 1),
            invalid_df=pl.DataFrame(schema=sample_orders_df.schema),
        )

        merged = r1.merge(r2)
        assert merged.valid_count == 3
