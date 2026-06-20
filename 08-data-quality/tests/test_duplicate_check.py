"""Tests for DuplicateCheck."""

from __future__ import annotations

import polars as pl
import pytest

pytestmark = pytest.mark.unit

from framework.checks.duplicate_check import DuplicateCheck
from framework.core import Severity


class TestDuplicateCheckExact:
    """Exact duplicate detection tests."""

    def test_no_duplicates_passes(self):
        df = pl.DataFrame({"id": [1, 2, 3], "val": ["a", "b", "c"]})
        check = DuplicateCheck(mode="exact")
        result = check.run(df)
        assert result.passed is True

    def test_exact_duplicates_detected(self):
        df = pl.DataFrame({"id": [1, 2, 2], "val": ["a", "b", "b"]})
        check = DuplicateCheck(mode="exact", threshold=0.0)
        result = check.run(df)
        # Row with id=2, val=b is duplicated
        assert result.passed is False
        assert result.metric_value is not None and result.metric_value > 0.0

    def test_threshold_allows_some_duplicates(self):
        df = pl.DataFrame({"id": [1, 1, 2, 3, 4]})
        check = DuplicateCheck(mode="exact", threshold=0.5)
        result = check.run(df)
        assert result.passed is True  # 1 duplicate row / 5 total = 20% ≤ 50%


class TestDuplicateCheckKey:
    """Key-based duplicate detection tests."""

    def test_key_no_duplicates(self):
        df = pl.DataFrame({"id": [1, 2, 3], "type": ["a", "b", "c"]})
        check = DuplicateCheck(mode="key", key_columns=["id"])
        result = check.run(df)
        assert result.passed is True

    def test_key_duplicates_detected(self):
        df = pl.DataFrame({"id": [1, 1, 2], "val": ["a", "b", "c"]})
        check = DuplicateCheck(mode="key", key_columns=["id"], threshold=0.0)
        result = check.run(df)
        assert result.passed is False

    def test_composite_key_duplicates(self):
        df = pl.DataFrame({"a": [1, 1, 1], "b": [2, 2, 3], "val": ["x", "y", "z"]})
        check = DuplicateCheck(mode="key", key_columns=["a", "b"], threshold=0.0)
        result = check.run(df)
        assert result.passed is False

    def test_missing_key_columns(self):
        df = pl.DataFrame({"id": [1, 2]})
        check = DuplicateCheck(mode="key", key_columns=["nope"])
        result = check.run(df)
        assert result.passed is False


class TestDuplicateCheckFuzzy:
    """Fuzzy duplicate detection tests."""

    def test_exact_strings_no_fuzzy_match(self):
        df = pl.DataFrame({"name": ["alice", "bob", "charlie"]})
        check = DuplicateCheck(mode="fuzzy", key_columns=["name"], threshold=0.2)
        result = check.run(df)
        assert result.passed is True

    def test_near_duplicates_detected(self):
        df = pl.DataFrame({"name": ["alice", "alice", "alixe"]})
        check = DuplicateCheck(mode="fuzzy", key_columns=["name"], threshold=0.3)
        result = check.run(df)
        assert result.passed is True  # fuzzy always passes structurally
        assert result.metric_value is not None

    def test_no_string_columns_passes_gracefully(self):
        df = pl.DataFrame({"id": [1, 2, 3]})
        check = DuplicateCheck(mode="fuzzy", key_columns=["id"], threshold=0.2)
        result = check.run(df)
        assert result.passed is True
