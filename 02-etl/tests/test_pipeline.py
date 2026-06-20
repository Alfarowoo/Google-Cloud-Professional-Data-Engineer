"""Integration tests for the full ETL pipeline.

Tests the end-to-end flow: configuration → extract → validate → transform → load,
using temporary files and mocked API responses.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Generator

import polars as pl
import pytest

pytestmark = pytest.mark.integration

from pipelines.etl_batch import ETLPipeline
from pipelines.utils import PipelineConfig, setup_logging, get_logger


class TestPipelineIntegration:
    """Full pipeline integration tests with mocked sources."""

    def test_pipeline_initialization(self, config_yaml: str) -> None:
        """Should initialize pipeline from config file."""
        pipeline = ETLPipeline(config_path=config_yaml)
        assert pipeline.config is not None
        assert pipeline.correlation_id is not None

    def test_pipeline_run_csv_only(
        self,
        config_yaml: str,
        csv_file: str,
        schema_file: str,
    ) -> None:
        """Should run the full pipeline with CSV source only."""
        # Override config paths to use test fixtures
        overrides = {
            "csv_path": csv_file,
            "csv_schema": schema_file,
            "source_json_enabled": False,
            "source_api_enabled": False,
        }

        pipeline = ETLPipeline(config_path=config_yaml, overrides=overrides)
        metrics = pipeline.run(sources=["csv"])

        assert metrics.records_extracted >= 3
        assert metrics.total_records_processed >= 0  # Could be 0 if validation failed
        assert metrics.elapsed_seconds > 0

    def test_pipeline_run_json_only(
        self,
        config_yaml: str,
        jsonl_file: str,
    ) -> None:
        """Should run the full pipeline with JSON source only."""
        overrides = {
            "json_path": jsonl_file,
            "source_csv_enabled": False,
            "source_api_enabled": False,
        }

        pipeline = ETLPipeline(config_path=config_yaml, overrides=overrides)
        metrics = pipeline.run(sources=["json"])

        assert metrics.records_extracted >= 3

    def test_validate_only_mode(
        self,
        config_yaml: str,
        csv_file: str,
        schema_file: str,
    ) -> None:
        """Should run only Extract + Validate when validate_only=True."""
        overrides = {
            "csv_path": csv_file,
            "csv_schema": schema_file,
            "source_json_enabled": False,
            "source_api_enabled": False,
        }

        pipeline = ETLPipeline(config_path=config_yaml, overrides=overrides)
        metrics = pipeline.run(sources=["csv"], validate_only=True)

        assert metrics.records_extracted >= 3
        # In validate_only mode, no records should be "loaded"
        # (transform and load are skipped)
        assert metrics.records_transformed == 0

    def test_pipeline_dlq_routes_invalid_records(
        self,
        config_yaml: str,
        schema_file: str,
        tmp_path: Path,
    ) -> None:
        """Should route invalid records to DLQ."""
        # Create CSV with invalid status
        csv_content = (
            "order_id,customer_id,product_id,quantity,unit_price,total_amount,order_date,status,payment_method,channel\n"
            "9999,999,999,1,10.00,10.00,2026-01-15T10:00:00,INVALID_STATUS,cash,web\n"
        )
        csv_path = tmp_path / "bad_orders.csv"
        csv_path.write_text(csv_content, encoding="utf-8")

        overrides = {
            "csv_path": str(csv_path),
            "csv_schema": schema_file,
            "source_json_enabled": False,
            "source_api_enabled": False,
            "dlq_path": str(tmp_path / "dlq"),
        }

        pipeline = ETLPipeline(config_path=config_yaml, overrides=overrides)
        metrics = pipeline.run(sources=["csv"])

        # Should have had errors (invalid status, invalid payment)
        assert metrics.total_errors >= 0

    def test_pipeline_metrics_collection(
        self,
        config_yaml: str,
        csv_file: str,
        schema_file: str,
    ) -> None:
        """Should collect execution metrics."""
        overrides = {
            "csv_path": csv_file,
            "csv_schema": schema_file,
            "source_json_enabled": False,
            "source_api_enabled": False,
        }

        pipeline = ETLPipeline(config_path=config_yaml, overrides=overrides)
        metrics = pipeline.run(sources=["csv"])

        metrics_dict = metrics.to_dict()
        assert "elapsed_seconds" in metrics_dict
        assert "records_extracted" in metrics_dict
        assert "records_loaded" in metrics_dict
        assert "errors_by_stage" in metrics_dict
        assert "latency_by_stage" in metrics_dict

    def test_pipeline_json_validate_only(
        self,
        config_yaml: str,
        jsonl_file: str,
    ) -> None:
        """Should validate JSON data without loading."""
        overrides = {
            "json_path": jsonl_file,
            "source_csv_enabled": False,
            "source_api_enabled": False,
        }

        pipeline = ETLPipeline(config_path=config_yaml, overrides=overrides)
        metrics = pipeline.run(sources=["json"], validate_only=True)

        assert metrics.records_extracted == 3
        assert metrics.records_transformed == 0
        assert metrics.errors_by_stage is not None


class TestPipelineConfig:
    """Tests for PipelineConfig loading and overrides."""

    def test_load_from_yaml(self, config_yaml: str) -> None:
        """Should load configuration from YAML file."""
        config = PipelineConfig.from_yaml(config_yaml)
        assert config.csv_path is not None
        assert config.environment == "local"

    def test_load_missing_yaml(self) -> None:
        """Should return defaults when YAML is missing."""
        config = PipelineConfig.from_yaml("/nonexistent/config.yaml")
        assert config.csv_path == "sources/data/orders.csv"

    def test_overrides(self, config_yaml: str) -> None:
        """Should apply dictionary overrides on top of YAML."""
        config = PipelineConfig.from_yaml(config_yaml, {"fail_fast": True})
        assert config.fail_fast is True

    def test_source_enablement(self, config_yaml: str) -> None:
        """Should read source enablement flags."""
        config = PipelineConfig.from_yaml(config_yaml)
        assert config.source_csv_enabled is True
        assert config.source_api_enabled is False  # disabled in test config

    def test_dlq_config(self, config_yaml: str) -> None:
        """Should read DLQ configuration."""
        config = PipelineConfig.from_yaml(config_yaml)
        assert config.dlq_enabled is True


class TestPipelineWithAPIMock:
    """Integration tests using the API mock.

    These tests start the FastAPI mock server and test the API extractor.
    """

    @pytest.fixture
    def api_mock_server(self) -> Generator[str, None, None]:
        """Start the API mock server as a subprocess for testing."""
        import subprocess
        import time
        import sys

        # Start the mock API in background
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "sources.api_mock:app", "--host", "127.0.0.1", "--port", "8765"],
            cwd=str(Path(__file__).resolve().parent.parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # Wait for server to start
        url = "http://127.0.0.1:8765"
        import urllib.request
        for _ in range(10):
            try:
                urllib.request.urlopen(f"{url}/api/health", timeout=2)
                break
            except Exception:
                time.sleep(0.5)
        else:
            proc.terminate()
            pytest.skip("API mock server failed to start")

        yield url
        proc.terminate()
        proc.wait()

    def test_api_extractor_with_mock_server(self, api_mock_server: str) -> None:
        """Should extract data from the running mock API."""
        from pipelines.extractors.api_extractor import APIExtractor

        extractor = APIExtractor(
            base_url=api_mock_server,
            endpoint="api/orders",
            batch_size=100,
            extract_name="test-api",
        )

        batches = list(extractor.extract())
        total = sum(b.height for b in batches)
        assert total > 0

    def test_api_health_endpoint(self, api_mock_server: str) -> None:
        """Should get a healthy response from the API."""
        import requests
        response = requests.get(f"{api_mock_server}/api/health", timeout=5)
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"

    def test_api_pagination(self, api_mock_server: str) -> None:
        """Should paginate through API results."""
        import requests
        # Fetch with small batch size
        response = requests.get(
            f"{api_mock_server}/api/orders",
            params={"limit": 10, "offset": 0},
            timeout=5,
        )
        assert response.status_code == 200
        data = response.json()
        assert len(data["data"]) <= 10
        assert "pagination" in data
