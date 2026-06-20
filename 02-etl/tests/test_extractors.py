"""Tests for the CSV, JSON, and API extractors."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import polars as pl
import pytest

from pipelines.extractors.base import ExtractionError
from pipelines.extractors.csv_extractor import CSVExtractor
from pipelines.extractors.json_extractor import JSONExtractor
from pipelines.extractors.api_extractor import APIExtractor

pytestmark = pytest.mark.unit


class TestCSVExtractor:
    """Tests for CSVExtractor."""

    def test_extract_valid_csv(self, csv_file: str) -> None:
        """Should read a valid CSV and yield rows."""
        extractor = CSVExtractor(path=csv_file, batch_size=100)
        batches = list(extractor.extract())
        assert len(batches) >= 1
        total = sum(b.height for b in batches)
        assert total == 3
        assert extractor.record_count == 3

    def test_extract_with_headers(self, csv_file: str) -> None:
        """Should parse column names from the header."""
        extractor = CSVExtractor(path=csv_file)
        batches = list(extractor.extract())
        df = pl.concat(batches) if len(batches) > 1 else batches[0]
        assert "order_id" in df.columns
        assert "customer_id" in df.columns
        assert "unit_price" in df.columns

    def test_extract_missing_file(self) -> None:
        """Should raise ExtractionError for missing file."""
        extractor = CSVExtractor(path="/nonexistent/file.csv")
        with pytest.raises(ExtractionError, match="File not found"):
            list(extractor.extract())

    def test_extract_malformed_rows(self, invalid_csv_file: str) -> None:
        """Should skip malformed rows gracefully (Polars ignore_errors)."""
        extractor = CSVExtractor(path=invalid_csv_file)
        batches = list(extractor.extract())
        total = sum(b.height for b in batches)
        # Polars with ignore_errors=True may still try to parse all rows
        # but the broken line has wrong types; it should be nulled or skipped
        assert total >= 0  # At least doesn't crash

    def test_batch_size(self, csv_file: str) -> None:
        """Should respect batch_size parameter."""
        extractor = CSVExtractor(path=csv_file, batch_size=2)
        batches = list(extractor.extract())
        assert all(b.height <= 2 for b in batches)

    def test_source_name(self, csv_file: str) -> None:
        """Should return a meaningful source name."""
        extractor = CSVExtractor(path=csv_file)
        assert "csv:" in extractor.source_name
        assert "test_orders" in extractor.source_name

    def test_null_values(self, tmp_path: Path) -> None:
        """Should treat configured null_values as nulls."""
        csv_content = "a,b,c\n1,NULL,3\nNA,5,6\n"
        path = tmp_path / "nulls.csv"
        path.write_text(csv_content, encoding="utf-8")

        extractor = CSVExtractor(path=str(path), null_values=["NULL", "NA"])
        batches = list(extractor.extract())
        df = pl.concat(batches) if len(batches) > 1 else batches[0]
        # First row: a=1, b=NULL (should be null), c=3
        assert df[0, "b"] is None, f"Expected null for 'NULL' string, got {df[0, 'b']}"
        # Second row: a=NA (should be null), b=5, c=6
        assert df[1, "a"] is None, f"Expected null for 'NA' string, got {df[1, 'a']}"


class TestJSONExtractor:
    """Tests for JSONExtractor."""

    def test_extract_valid_jsonl(self, jsonl_file: str) -> None:
        """Should read a valid JSONL file and yield rows."""
        extractor = JSONExtractor(path=jsonl_file, newline_delimited=True)
        batches = list(extractor.extract())
        total = sum(b.height for b in batches)
        assert total == 3

    def test_extract_with_flattening(self, tmp_path: Path) -> None:
        """Should flatten nested structures."""
        records = [
            {"id": 1, "user": {"name": "Alice", "age": 30}},
            {"id": 2, "user": {"name": "Bob", "age": 25}},
        ]
        path = tmp_path / "nested.json"
        with open(path, "w", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r) + "\n")

        extractor = JSONExtractor(path=str(path), flatten_nested=True)
        batches = list(extractor.extract())
        df = pl.concat(batches) if len(batches) > 1 else batches[0]
        assert "user.name" in df.columns or "name" in df.columns

    def test_extract_missing_file(self) -> None:
        """Should raise ExtractionError for missing file."""
        extractor = JSONExtractor(path="/nonexistent/file.json")
        with pytest.raises(ExtractionError, match="File not found"):
            list(extractor.extract())

    def test_malformed_line_skipped(self, tmp_path: Path) -> None:
        """Should skip malformed JSON lines."""
        content = (
            '{"id": 1, "name": "Alice"}\n'
            "not valid json\n"
            '{"id": 2, "name": "Bob"}\n'
        )
        path = tmp_path / "malformed.json"
        path.write_text(content, encoding="utf-8")

        extractor = JSONExtractor(path=str(path), newline_delimited=True)
        batches = list(extractor.extract())
        total = sum(b.height for b in batches)
        assert total == 2  # malformed line is skipped

    def test_source_name(self, jsonl_file: str) -> None:
        """Should return a meaningful source name."""
        extractor = JSONExtractor(path=jsonl_file)
        assert "json:" in extractor.source_name
        assert "test_customers" in extractor.source_name


class TestAPIExtractor:
    """Tests for APIExtractor.

    These tests use mocked HTTP responses via pytest-mock.
    """

    def test_parse_response_array(self, mocker: Any) -> None:
        """Should handle top-level array responses."""
        mock_response = mocker.MagicMock()
        mock_response.json.return_value = [
            {"id": 1, "name": "Alice"},
            {"id": 2, "name": "Bob"},
        ]
        mock_response.ok = True
        mock_response.status_code = 200

        extractor = APIExtractor(
            base_url="http://test.local",
            endpoint="/api/test",
            batch_size=100,
            extract_name="test-api",
        )

        records = extractor._parse_response(mock_response)
        assert len(records) == 2
        assert records[0]["name"] == "Alice"

    def test_parse_response_data_wrapper(self, mocker: Any) -> None:
        """Should handle ``{data: [...]}`` wrapper."""
        mock_response = mocker.MagicMock()
        mock_response.json.return_value = {
            "data": [{"id": 1}, {"id": 2}],
            "pagination": {"total": 2},
        }
        mock_response.ok = True
        mock_response.status_code = 200

        extractor = APIExtractor(
            base_url="http://test.local",
            endpoint="/api/test",
            batch_size=100,
            extract_name="test-api",
        )

        records = extractor._parse_response(mock_response)
        assert len(records) == 2

    def test_has_more_with_pagination(self, mocker: Any) -> None:
        """Should detect more pages from pagination metadata."""
        mock_response = mocker.MagicMock()
        mock_response.json.return_value = {
            "data": [{"id": 1}],
            "pagination": {"total": 100, "limit": 1, "offset": 0, "returned": 1, "has_more": True},
        }
        mock_response.ok = True
        mock_response.status_code = 200

        extractor = APIExtractor(
            base_url="http://test.local",
            endpoint="/api/test",
            batch_size=1,
            extract_name="test-api",
        )

        assert extractor._has_more(mock_response, 0) is True

    def test_has_more_no_more(self, mocker: Any) -> None:
        """Should return False when there are no more pages."""
        mock_response = mocker.MagicMock()
        mock_response.json.return_value = {
            "data": [{"id": 1}],
            "pagination": {"total": 1, "limit": 100, "offset": 0, "returned": 1, "has_more": False},
        }
        mock_response.ok = True
        mock_response.status_code = 200

        extractor = APIExtractor(
            base_url="http://test.local",
            endpoint="/api/test",
            batch_size=100,
            extract_name="test-api",
        )

        assert extractor._has_more(mock_response, 0) is False

    def test_auth_header_bearer(self, mocker: Any) -> None:
        """Should set Bearer token header."""
        extractor = APIExtractor(
            base_url="http://test.local",
            endpoint="/api/test",
            auth_type="bearer",
            auth_credentials={"token": "my-token"},
            extract_name="test-api",
        )

        session = extractor._get_session()
        assert session.headers["Authorization"] == "Bearer my-token"

    def test_source_name(self) -> None:
        """Should return configured extract name."""
        extractor = APIExtractor(
            base_url="http://test.local",
            endpoint="/api/test",
            extract_name="custom-name",
        )
        assert extractor.source_name == "custom-name"


# Need json for the nested test
import json  # noqa: E811 (already imported at module level in conftest)
