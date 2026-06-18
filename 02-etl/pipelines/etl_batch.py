"""Main ETL pipeline orchestrator.

Coordinates the full ETL workflow:
  Extract → Validate → Transform → Load

With:
  - Configurable source selection (csv, json, api, all)
  - Pipeline stage checkpoint tracking
  - Error handling with retry (exponential backoff)
  - Dead Letter Queue for failed records
  - Structured JSON logging with correlation IDs
  - Metrics collection and reporting
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import polars as pl
import yaml

from pipelines.utils import (
    DeadLetterQueue,
    DLQEntry,
    PipelineConfig,
    PipelineMetrics,
    CheckpointTracker,
    setup_logging,
    get_logger,
    set_correlation_id,
    new_correlation_id,
    with_retry,
    resolve_path,
)

from pipelines.extractors.csv_extractor import CSVExtractor
from pipelines.extractors.json_extractor import JSONExtractor
from pipelines.extractors.api_extractor import APIExtractor
from pipelines.extractors.base import ExtractionError

from pipelines.validators.schema_validator import SchemaValidator
from pipelines.validators.business_validator import BusinessValidator
from pipelines.validators.quality_validator import QualityValidator
from pipelines.validators.base import ValidationResult

from pipelines.transformers.data_cleaner import DataCleaner
from pipelines.transformers.data_enricher import DataEnricher
from pipelines.transformers.aggregator import DailySalesAggregator

from pipelines.loaders.parquet_loader import ParquetLoader
from pipelines.loaders.bigquery_loader import BigQueryLoader


class ETLPipeline:
    """Full ETL pipeline that orchestrates Extract → Validate → Transform → Load.

    Usage::

        pipeline = ETLPipeline("config/pipeline_config.yaml")
        pipeline.run(sources=["csv", "json", "api"])
    """

    def __init__(
        self,
        config_path: str = "config/pipeline_config.yaml",
        overrides: Optional[dict[str, Any]] = None,
    ) -> None:
        self._config_path = config_path
        self._overrides = overrides or {}
        self.config: PipelineConfig = PipelineConfig.from_yaml(config_path, overrides)
        self.correlation_id: str = new_correlation_id(self.config.correlation_id_prefix)

        # Set up logging
        log_dir = "logs"
        setup_logging(
            level="INFO",
            json_format=True,
            log_dir=log_dir,
            correlation_id=self.correlation_id,
        )
        self.logger = get_logger("pipeline")

        # Infrastructure
        self.dlq = DeadLetterQueue(
            enabled=self.config.dlq_enabled,
            path=self.config.dlq_path,
        )
        self.checkpoints = CheckpointTracker(
            correlation_id=self.correlation_id,
            base_path="logs/checkpoints",
        )
        self.metrics = PipelineMetrics()

        self.logger.info(
            "ETL Pipeline initialized — correlation_id=%s, config=%s",
            self.correlation_id,
            config_path,
        )

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def run(
        self,
        sources: Optional[list[str]] = None,
        validate_only: bool = False,
    ) -> PipelineMetrics:
        """Execute the full ETL pipeline.

        Args:
            sources: List of source types to process (e.g. ``["csv", "json", "api"]``).
                     Defaults to all enabled sources from config.
            validate_only: If True, run Extract + Validate only (skip Transform + Load).

        Returns:
            PipelineMetrics with execution statistics.
        """
        self.logger.info(
            "Pipeline started — sources=%s, validate_only=%s",
            sources or "all",
            validate_only,
        )

        source_list = self._resolve_sources(sources)
        self.logger.info("Active sources: %s", source_list)

        for source in source_list:
            try:
                self._process_source(source, validate_only)
            except Exception as exc:
                self.logger.error(
                    "Fatal error processing source '%s': %s",
                    source,
                    exc,
                    exc_info=True,
                )
                self.metrics.errors_by_stage[f"source:{source}"] += 1
                if self.config.fail_fast:
                    raise

        # Flush DLQ
        dlq_file = self.dlq.flush()
        if dlq_file:
            self.metrics.dlq_count = self.dlq.count

        # Finalize metrics
        self.metrics.end_time = time.time()
        self._report_metrics()

        return self.metrics

    # ------------------------------------------------------------------
    # Source processing
    # ------------------------------------------------------------------

    def _resolve_sources(self, sources: Optional[list[str]]) -> list[str]:
        """Resolve the list of sources to process."""
        all_sources = ["csv", "json", "api"]
        if sources:
            return [s for s in sources if s in all_sources]

        enabled = []
        if self.config.source_csv_enabled:
            enabled.append("csv")
        if self.config.source_json_enabled:
            enabled.append("json")
        if self.config.source_api_enabled:
            enabled.append("api")
        return enabled or all_sources

    def _process_source(self, source: str, validate_only: bool) -> None:
        """Process all data from a single source through the pipeline stages."""
        self.logger.info("=== Processing source: %s ===", source)

        # --- Checkpoint check ---
        stage_prefix = f"extract_{source}"
        if self.checkpoints.is_stage_completed(stage_prefix):
            self.logger.info("Source '%s' already completed (checkpoint). Skipping.", source)
            return

        # --- Extract ---
        with self.metrics.stage_timer(f"extract_{source}"):
            extractor = self._build_extractor(source)
            if extractor is None:
                self.logger.warning("No extractor configured for source '%s' — skipping", source)
                return

            all_data: list[pl.DataFrame] = []
            try:
                for batch in extractor.extract():
                    batch = extractor.validate_extracted(batch)
                    if batch.height > 0:
                        all_data.append(batch)
                    self.logger.info(
                        "[%s] Extracted batch: %d rows (total so far: %d)",
                        source,
                        batch.height,
                        extractor.record_count,
                    )
            except ExtractionError as exc:
                self.logger.error("[%s] Extraction failed: %s", source, exc)
                self.metrics.errors_by_stage[f"extract_{source}"] += 1
                self.dlq.put(DLQEntry(
                    record={"source": source, "error": str(exc)},
                    source=source,
                    stage="extract",
                    error=str(exc),
                ))
                if self.config.fail_fast:
                    raise
                return

            if not all_data:
                self.logger.warning("[%s] No data extracted", source)
                return

            df = pl.concat(all_data) if len(all_data) > 1 else all_data[0]
            self.metrics.records_extracted += df.height
            self.checkpoints.complete_stage(f"extract_{source}", {"rows": df.height})
            self.logger.info("[%s] Extraction complete: %d rows", source, df.height)

        # --- Validate ---
        with self.metrics.stage_timer(f"validate_{source}"):
            df = self._validate(df, source)

        if validate_only:
            self.logger.info("[%s] Validate-only mode — skipping Transform and Load", source)
            return

        # --- Transform ---
        with self.metrics.stage_timer(f"transform_{source}"):
            df = self._transform(df, source)

        # --- Load ---
        with self.metrics.stage_timer(f"load_{source}"):
            self._load(df, source)

        self.checkpoints.complete_stage(f"load_{source}", {"rows": df.height})
        self.logger.info("=== Source '%s' complete ===", source)

    # ------------------------------------------------------------------
    # Stage: Extract
    # ------------------------------------------------------------------

    def _build_extractor(self, source: str) -> Any:
        """Build the appropriate extractor for the given source type."""
        base_dir = Path(self._config_path).resolve().parent.parent  # 02-etl/

        if source == "csv":
            return CSVExtractor(
                path=resolve_path(self.config.csv_path, str(base_dir)),
                schema_path=resolve_path(self.config.csv_schema, str(base_dir)),
                delimiter=self.config.csv_delimiter,
                has_header=self.config.csv_has_header,
                encoding=self.config.csv_encoding,
                null_values=self.config.csv_null_values,
            )
        elif source == "json":
            return JSONExtractor(
                path=resolve_path(self.config.json_path, str(base_dir)),
                newline_delimited=self.config.json_newline_delimited,
                encoding=self.config.json_encoding,
                flatten_nested=self.config.json_flatten_nested,
            )
        elif source == "api":
            return APIExtractor(
                base_url=self.config.api_base_url,
                endpoint="api/orders",
                batch_size=self.config.api_batch_size,
                timeout=self.config.api_timeout,
                auth_type="none",
                requests_per_second=self.config.api_requests_per_second,
                extract_name="api-orders",
            )
        return None

    # ------------------------------------------------------------------
    # Stage: Validate
    # ------------------------------------------------------------------

    def _validate(self, df: pl.DataFrame, source: str) -> pl.DataFrame:
        """Run all validators on the DataFrame.

        Invalid records are sent to the DLQ. Returns only valid records.
        """
        base_dir = Path(self._config_path).resolve().parent.parent
        schema_path = resolve_path(self.config.csv_schema, str(base_dir))

        # Build lookup data for business validator (from the data itself)
        lookup_data: dict[str, set[int]] = {}
        for col in ("customer_id", "product_id", "order_id"):
            if col in df.columns:
                # Extract unique IDs from current batch
                ids = df[col].drop_nulls().unique().to_list()
                lookup_data[col] = set(int(v) for v in ids if v is not None)

        validators = [
            ("schema", SchemaValidator(schema_path=schema_path, strict=False)),
            ("business", BusinessValidator(lookup_data=lookup_data)),
            ("quality", QualityValidator(
                null_threshold=self.config.null_threshold,
                max_null_threshold=self.config.null_threshold,
                pk_columns=["order_id"],
            )),
        ]

        result: Optional[ValidationResult] = None

        for name, validator in validators:
            try:
                vr = validator.validate(df)
                self.metrics.records_validated[name] = (
                    self.metrics.records_validated.get(name, 0) + vr.valid_count
                )
                self.logger.info(
                    "[%s] Validator '%s': %d valid, %d invalid",
                    source,
                    name,
                    vr.valid_count,
                    vr.invalid_count,
                )

                # Send invalid records to DLQ
                if vr.invalid_count > 0:
                    for row in vr.invalid_df.iter_rows(named=True):
                        self.dlq.put(DLQEntry(
                            record=row,
                            source=source,
                            stage="validate",
                            error=row.get("_errors", f"Validation failed: {name}"),
                        ))

                result = vr if result is None else result.merge(vr)
                df = result.valid_df

            except Exception as exc:
                self.logger.error(
                    "[%s] Validator '%s' crashed: %s",
                    source,
                    name,
                    exc,
                    exc_info=True,
                )
                self.metrics.errors_by_stage[f"validate_{name}"] += 1
                if self.config.fail_fast:
                    raise

        return df

    # ------------------------------------------------------------------
    # Stage: Transform
    # ------------------------------------------------------------------

    def _transform(self, df: pl.DataFrame, source: str) -> pl.DataFrame:
        """Run all transformers on the DataFrame."""
        transformers = [
            DataCleaner(drop_duplicates=True, trim_strings=True),
            DataEnricher(
                add_date_dimensions=True,
                add_margin=True,
                add_tax=True,
                tax_rate=0.08,
            ),
        ]

        result = df
        for transformer in transformers:
            try:
                result = transformer.transform(result)
                self.logger.info(
                    "[%s] Transformer '%s': %d rows out",
                    source,
                    transformer.name,
                    result.height,
                )
            except Exception as exc:
                self.logger.error(
                    "[%s] Transformer '%s' failed: %s",
                    source,
                    transformer.name,
                    exc,
                    exc_info=True,
                )
                self.metrics.errors_by_stage[f"transform_{transformer.name}"] += 1
                if self.config.fail_fast:
                    raise

        self.metrics.records_transformed += result.height
        return result

    # ------------------------------------------------------------------
    # Stage: Load
    # ------------------------------------------------------------------

    def _load(self, df: pl.DataFrame, source: str) -> None:
        """Load the DataFrame using configured loaders."""
        # Parquet loader
        if self.config.load_format in ("parquet", "all"):
            loader = ParquetLoader(
                output_dir=self.config.output_dir,
                partition_by=self.config.partition_by,
                compression=self.config.compression,
            )
            try:
                count = loader.load(df, entity=source)
                self.metrics.records_loaded += count
                self.logger.info("[%s] Parquet load: %d records", source, count)
            except Exception as exc:
                self.logger.error("[%s] Parquet load failed: %s", source, exc, exc_info=True)
                self.metrics.errors_by_stage["load_parquet"] += 1
                if self.config.fail_fast:
                    raise

        # BigQuery / SQLite mock
        bq_loader = BigQueryLoader(
            mode="local",
            db_path=self.config.sqlite_db_path,
        )
        try:
            count = bq_loader.load(df, entity=source)
            self.logger.info("[%s] BigQuery (SQLite) load: %d records", source, count)
        except Exception as exc:
            self.logger.error("[%s] BigQuery load failed: %s", source, exc, exc_info=True)
            self.metrics.errors_by_stage["load_bigquery"] += 1
            if self.config.fail_fast:
                raise

    # ------------------------------------------------------------------
    # Metrics & Reporting
    # ------------------------------------------------------------------

    def _report_metrics(self) -> None:
        """Log and persist pipeline metrics."""
        metrics_dict = self.metrics.to_dict()
        metrics_json = json.dumps(metrics_dict, indent=2, default=str)

        self.logger.info("=== Pipeline Complete ===")
        self.logger.info("Metrics:\n%s", metrics_json)

        # Write metrics to file
        metrics_dir = Path("logs/metrics")
        metrics_dir.mkdir(parents=True, exist_ok=True)
        metrics_file = metrics_dir / f"metrics_{self.correlation_id}.json"
        with open(metrics_file, "w", encoding="utf-8") as f:
            f.write(metrics_json)

        # Check alert thresholds
        if metrics_dict["error_rate"] > 0.1:
            self.logger.warning(
                "ALERT: Error rate %.1f%% exceeds threshold 10%%",
                metrics_dict["error_rate"] * 100,
            )
        if metrics_dict["elapsed_seconds"] > 300:
            self.logger.warning(
                "ALERT: Pipeline took %.1fs (threshold 300s)",
                metrics_dict["elapsed_seconds"],
            )

        self.logger.info(
            "Pipeline finished — %d records loaded, %d errors, %.2fs elapsed",
            metrics_dict["records_loaded"],
            metrics_dict["total_errors"],
            metrics_dict["elapsed_seconds"],
        )
