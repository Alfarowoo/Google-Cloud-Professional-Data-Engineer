"""Tests for RangeCheck."""

from __future__ import annotations

import polars as pl
import pytest

pytestmark = pytest.mark.unit

from framework.checks.range_check import RangeCheck
from framework.core import Severity


class TestRangeCheck:
    """Numeric, date, string-length, and pattern validation tests."""

    def test_numeric_within_range_passes(self):
        df = pl.DataFrame({"price": [10.0, 20.0, 30.0]})
        check = RangeCheck(column="price", min_value=0.0, max_value=100.0)
        result = check.run(df)
        assert result.passed is True

    def test_numeric_outside_range_fails(self):
        df = pl.DataFrame({"price": [-5.0, 10.0, 200.0]})
        check = RangeCheck(column="price", min_value=0.0, max_value=100.0)
        result = check.run(df)
        assert result.passed is False

    def test_percentile_range(self):
        df = pl.DataFrame({"val": list(range(1, 101))})
        check = RangeCheck(column="val", percentile_range=(0.05, 0.95))
        result = check.run(df)
        # Values below 5th and above 95th percentile flagged
        assert not result.passed  # should flag 5 + 5 = 10 values

    def test_string_length_validation(self):
        df = pl.DataFrame({"name": ["a", "ab", "abc"]})
        check = RangeCheck(column="name", min_length=2)
        result = check.run(df)
        assert result.passed is False

    def test_regex_pattern_validation(self):
        df = pl.DataFrame({"email": ["alice@co", "bob@co", "not-email"]})
        check = RangeCheck(column="email", pattern=r".+@.+\..+")
        result = check.run(df)
        assert result.passed is False
        assert result.metric_value > 0.0

    def test_date_range_validation(self):
        df = pl.DataFrame({"dt": ["2022-01-01", "2023-06-15", "2024-12-31"]})
        df = df.with_columns(pl.col("dt").str.to_date())
        check = RangeCheck(column="dt", min_date="2022-06-01", max_date="2024-01-01")
        result = check.run(df)
        assert result.passed is False

    def test_missing_column_returns_failure(self):
        df = pl.DataFrame({"a": [1]})
        check = RangeCheck(column="missing")
        result = check.run(df)
        assert result.passed is False

    def test_threshold_allows_some_failures(self):
        df = pl.DataFrame({"val": [1, 2, 100]})
        check = RangeCheck(column="val", max_value=10, threshold=0.5)
        result = check.run(df)
        assert result.passed is True  # 1/3 = 33% <= 50%

    def test_severity_propagation(self):
        df = pl.DataFrame({"val": [999]})
        check = RangeCheck(column="val", max_value=100, severity=Severity.CRITICAL)
        result = check.run(df)
        assert result.severity == Severity.CRITICAL

    def test_empty_dataframe(self):
        df = pl.DataFrame(schema={"val": pl.Float64})
        check = RangeCheck(column="val", min_value=0.0, max_value=100.0)
        result = check.run(df)
        assert result.passed is True
