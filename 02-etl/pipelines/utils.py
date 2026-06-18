"""Shared utilities for the ETL pipeline.

Provides:
  - Structured JSON logging with correlation IDs
  - YAML configuration loader with type-safe access
  - Dead Letter Queue management
  - Retry with exponential backoff
  - Metrics collection
  - Checkpoint tracking
"""

from __future__ import annotations

import json
import logging
import os
import queue
import random
import threading
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional, TypeVar

import yaml

# ---------------------------------------------------------------------------
# Type variables
# ---------------------------------------------------------------------------

F = TypeVar("F", bound=Callable[..., Any])
T = TypeVar("T")

# ---------------------------------------------------------------------------
# Correlation ID management
# ---------------------------------------------------------------------------

_active_correlation_id: threading.local = threading.local()


def get_correlation_id() -> str:
    """Return the active correlation ID for the current thread."""
    try:
        return _active_correlation_id.value
    except AttributeError:
        _active_correlation_id.value = new_correlation_id()
        return _active_correlation_id.value


def set_correlation_id(cid: str) -> None:
    """Set the correlation ID for the current thread."""
    _active_correlation_id.value = cid


def new_correlation_id(prefix: str = "etl") -> str:
    """Generate a new correlation ID with an optional prefix."""
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class CorrelationIDFilter(logging.Filter):
    """Logging filter that injects the correlation ID into every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = get_correlation_id()
        return True


# ---------------------------------------------------------------------------
# Structured JSON Formatter
# ---------------------------------------------------------------------------


class StructuredJSONFormatter(logging.Formatter):
    """Format log records as JSON lines for structured logging."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
            "message": record.getMessage(),
            "correlation_id": getattr(record, "correlation_id", "N/A"),
        }
        if record.exc_info and record.exc_info[0]:
            log_entry["exception"] = self.formatException(record.exc_info)
        if hasattr(record, "extra_data"):
            log_entry["extra"] = record.extra_data
        return json.dumps(log_entry, default=str)


# ---------------------------------------------------------------------------
# Logger factory
# ---------------------------------------------------------------------------


def setup_logging(
    level: str = "INFO",
    json_format: bool = True,
    log_dir: Optional[str] = None,
    correlation_id: Optional[str] = None,
) -> logging.Logger:
    """Configure and return the root pipeline logger.

    Args:
        level: One of DEBUG, INFO, WARNING, ERROR.
        json_format: If True use structured JSON formatter.
        log_dir: Optional directory for file logging.
        correlation_id: If set, use as the initial correlation ID.

    Returns:
        Configured root logger.
    """
    if correlation_id:
        set_correlation_id(correlation_id)

    root = logging.getLogger("etl")
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.handlers.clear()

    # Console handler
    console = logging.StreamHandler()
    if json_format:
        console.setFormatter(StructuredJSONFormatter())
    else:
        console.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] (%(correlation_id)s) %(message)s"))
    console.addFilter(CorrelationIDFilter())
    root.addHandler(console)

    # File handler
    if log_dir:
        log_path = Path(log_dir)
        log_path.mkdir(parents=True, exist_ok=True)
        cid = get_correlation_id()
        file_handler = logging.FileHandler(
            log_path / f"pipeline_{cid}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        if json_format:
            file_handler.setFormatter(StructuredJSONFormatter())
        else:
            file_handler.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] (%(correlation_id)s) %(message)s")
            )
        file_handler.addFilter(CorrelationIDFilter())
        root.addHandler(file_handler)

    return root


def get_logger(name: str) -> logging.Logger:
    """Get a child logger under the etl namespace."""
    return logging.getLogger(f"etl.{name}")


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


@dataclass
class PipelineConfig:
    """Type-safe pipeline configuration loaded from YAML."""

    # Sources
    csv_path: str = "sources/data/orders.csv"
    csv_schema: str = "sources/schemas/order_schema.json"
    csv_delimiter: str = ","
    csv_has_header: bool = True
    csv_encoding: str = "utf-8"
    csv_null_values: list[str] = field(default_factory=lambda: ["", "NULL", "null", "NA", "N/A"])

    json_path: str = "sources/data/customers.json"
    json_newline_delimited: bool = True
    json_encoding: str = "utf-8"
    json_flatten_nested: bool = True

    api_base_url: str = "http://localhost:8000"
    api_batch_size: int = 1000
    api_timeout: int = 30
    api_requests_per_second: int = 10

    # Validation
    fail_fast: bool = False
    null_threshold: float = 0.05

    # Retry
    retry_max_attempts: int = 3
    retry_base_delay: float = 1.0
    retry_max_delay: float = 60.0
    retry_exponential_base: float = 2.0
    retry_jitter: bool = True

    # DLQ
    dlq_enabled: bool = True
    dlq_path: str = "logs/dlq"

    # Loading
    load_format: str = "parquet"
    output_dir: str = "../01-data-lake/raw"
    partition_by: str = "date"
    compression: str = "snappy"

    # BigQuery mock (SQLite)
    sqlite_db_path: str = "data/bigquery_mock.db"

    # Environment
    environment: str = "local"
    correlation_id_prefix: str = "etl"

    # Source enablement
    source_csv_enabled: bool = True
    source_json_enabled: bool = True
    source_api_enabled: bool = True

    @classmethod
    def from_yaml(cls, path: str, overrides: Optional[dict[str, Any]] = None) -> "PipelineConfig":
        """Load config from a YAML file, optionally overlaying values."""
        path_obj = Path(path)
        if not path_obj.exists():
            get_logger("config").warning("Config file not found: %s — using defaults", path)
            return cls()

        with open(path_obj, encoding="utf-8") as f:
            raw: dict[str, Any] = yaml.safe_load(f) or {}

        cfg = cls()

        # Map YAML structure to dataclass fields
        if "sources" in raw:
            src = raw["sources"]
            if "csv" in src:
                csv_cfg = src["csv"]
                cfg.csv_path = csv_cfg.get("path", cfg.csv_path)
                cfg.csv_schema = csv_cfg.get("schema", cfg.csv_schema)
                cfg.csv_delimiter = csv_cfg.get("delimiter", cfg.csv_delimiter)
                cfg.csv_has_header = csv_cfg.get("has_header", cfg.csv_has_header)
                cfg.csv_encoding = csv_cfg.get("encoding", cfg.csv_encoding)
                cfg.csv_null_values = csv_cfg.get("null_values", cfg.csv_null_values)
                cfg.source_csv_enabled = csv_cfg.get("enabled", cfg.source_csv_enabled)
            if "json" in src:
                json_cfg = src["json"]
                cfg.json_path = json_cfg.get("path", cfg.json_path)
                cfg.json_newline_delimited = json_cfg.get("newline_delimited", cfg.json_newline_delimited)
                cfg.json_encoding = json_cfg.get("encoding", cfg.json_encoding)
                cfg.json_flatten_nested = json_cfg.get("flatten_nested", cfg.json_flatten_nested)
                cfg.source_json_enabled = json_cfg.get("enabled", cfg.source_json_enabled)
            if "api" in src:
                api_cfg = src["api"]
                cfg.api_base_url = api_cfg.get("base_url", cfg.api_base_url)
                cfg.api_batch_size = api_cfg.get("batch_size", cfg.api_batch_size)
                cfg.api_timeout = api_cfg.get("timeout", cfg.api_timeout)
                cfg.api_requests_per_second = api_cfg.get("rate_limit", {}).get(
                    "requests_per_second", cfg.api_requests_per_second
                )
                cfg.source_api_enabled = api_cfg.get("enabled", cfg.source_api_enabled)

        if "validation" in raw:
            val = raw["validation"]
            cfg.fail_fast = val.get("fail_fast", cfg.fail_fast)
            cfg.null_threshold = val.get("null_threshold", cfg.null_threshold)

        if "retry" in raw:
            ret = raw["retry"]
            cfg.retry_max_attempts = ret.get("max_attempts", cfg.retry_max_attempts)
            cfg.retry_base_delay = ret.get("base_delay", cfg.retry_base_delay)
            cfg.retry_max_delay = ret.get("max_delay", cfg.retry_max_delay)
            cfg.retry_exponential_base = ret.get("exponential_base", cfg.retry_exponential_base)
            cfg.retry_jitter = ret.get("jitter", cfg.retry_jitter)

        if "loading" in raw:
            ld = raw["loading"]
            cfg.load_format = ld.get("format", cfg.load_format)
            cfg.output_dir = ld.get("output_dir", cfg.output_dir)
            cfg.partition_by = ld.get("partition_by", cfg.partition_by)
            cfg.compression = ld.get("compression", cfg.compression)
            if "sqlite" in ld:
                cfg.sqlite_db_path = ld["sqlite"].get("db_path", cfg.sqlite_db_path)

        if "pipeline" in raw:
            pl = raw["pipeline"]
            cfg.environment = pl.get("environment", cfg.environment)
            cfg.correlation_id_prefix = pl.get("correlation_id_prefix", cfg.correlation_id_prefix)

        if "dead_letter_queue" in raw:
            dlq = raw["dead_letter_queue"]
            cfg.dlq_enabled = dlq.get("enabled", cfg.dlq_enabled)
            cfg.dlq_path = dlq.get("path", cfg.dlq_path)

        # Apply any runtime overrides
        if overrides:
            for key, value in overrides.items():
                if hasattr(cfg, key):
                    setattr(cfg, key, value)

        return cfg


# ---------------------------------------------------------------------------
# Dead Letter Queue
# ---------------------------------------------------------------------------


@dataclass
class DLQEntry:
    """A single entry in the Dead Letter Queue."""

    record: dict[str, Any]
    source: str
    stage: str
    error: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    correlation_id: str = field(default_factory=get_correlation_id)
    retry_count: int = 0


class DeadLetterQueue:
    """Thread-safe dead letter queue for storing failed records.

    Failed records are kept in memory and periodically flushed to disk
    as JSON Lines files.
    """

    def __init__(self, enabled: bool = True, path: str = "logs/dlq") -> None:
        self.enabled = enabled
        self.path = Path(path)
        self._entries: queue.Queue[DLQEntry] = queue.Queue()
        self._count: int = 0
        self._lock = threading.Lock()
        self._logger = get_logger("dlq")

        if enabled:
            self.path.mkdir(parents=True, exist_ok=True)

    def put(self, entry: DLQEntry) -> None:
        """Add a failed record to the DLQ."""
        if not self.enabled:
            return
        self._entries.put(entry)
        with self._lock:
            self._count += 1

    @property
    def count(self) -> int:
        """Return the total number of enqueued items."""
        with self._lock:
            return self._count

    def drain(self) -> list[DLQEntry]:
        """Drain all entries from the queue."""
        items: list[DLQEntry] = []
        while not self._entries.empty():
            try:
                items.append(self._entries.get_nowait())
            except queue.Empty:
                break
        with self._lock:
            self._count -= len(items)
            if self._count < 0:
                self._count = 0
        return items

    def flush(self) -> Path | None:
        """Write all queued entries to a JSON Lines file and return the path."""
        if not self.enabled:
            return None
        items = self.drain()
        if not items:
            return None

        cid = get_correlation_id()
        filename = f"dlq_{cid}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
        filepath = self.path / filename

        with open(filepath, "w", encoding="utf-8") as f:
            for entry in items:
                f.write(json.dumps(asdict(entry), default=str) + "\n")

        self._logger.info("Flushed %d DLQ entries to %s", len(items), filepath)
        return filepath


# ---------------------------------------------------------------------------
# Retry helper
# ---------------------------------------------------------------------------


class MaxRetriesExceeded(Exception):
    """Raised when all retry attempts are exhausted."""

    def __init__(self, message: str, attempts: int, last_error: Exception | None = None) -> None:
        super().__init__(message)
        self.attempts = attempts
        self.last_error = last_error


def with_retry(
    fn: Callable[..., T],
    *args: Any,
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
    exponential_base: float = 2.0,
    jitter: bool = True,
    retryable_exceptions: tuple[type[Exception], ...] = (Exception,),
    **kwargs: Any,
) -> T:
    """Execute *fn* with exponential-backoff retry.

    Implements full jitter: delay = random(0, min(max_delay, base_delay * 2^attempt))
    """
    logger = get_logger("retry")
    last_exc: Exception | None = None

    for attempt in range(1, max_attempts + 1):
        try:
            return fn(*args, **kwargs)
        except retryable_exceptions as exc:
            last_exc = exc
            if attempt == max_attempts:
                logger.error(
                    "All %d retry attempts exhausted for %s: %s",
                    max_attempts,
                    fn.__name__,
                    exc,
                )
                raise MaxRetriesExceeded(
                    f"Failed after {max_attempts} attempts: {exc}",
                    attempts=attempt,
                    last_error=exc,
                ) from exc

            delay = min(max_delay, base_delay * (exponential_base ** (attempt - 1)))
            if jitter:
                delay = random.uniform(0, delay)

            logger.warning(
                "Attempt %d/%d failed for %s — retrying in %.2fs: %s",
                attempt,
                max_attempts,
                fn.__name__,
                delay,
                exc,
            )
            time.sleep(delay)

    # Should never reach here
    raise MaxRetriesExceeded(f"Unknown retry failure for {fn.__name__}", attempts=max_attempts, last_error=last_exc)


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


@dataclass
class PipelineMetrics:
    """Collects pipeline execution metrics."""

    start_time: float = field(default_factory=time.time)
    end_time: float = 0.0
    records_extracted: int = 0
    records_validated: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    records_transformed: int = 0
    records_loaded: int = 0
    errors_by_stage: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    dlq_count: int = 0
    latency_by_stage: dict[str, float] = field(default_factory=dict)

    def stage_timer(self, stage_name: str) -> "_StageTimer":
        """Create a context manager that times a stage."""
        return _StageTimer(self, stage_name)

    @property
    def total_records_processed(self) -> int:
        """Total records that made it through the pipeline."""
        return self.records_loaded

    @property
    def total_errors(self) -> int:
        """Total errors across all stages."""
        return sum(self.errors_by_stage.values())

    @property
    def elapsed_seconds(self) -> float:
        """Pipeline wall-clock time in seconds."""
        end = self.end_time if self.end_time else time.time()
        return end - self.start_time

    @property
    def error_rate(self) -> float:
        """Fraction of (errors) / (errors + loaded)."""
        total = self.total_errors + self.total_records_processed
        return self.total_errors / total if total > 0 else 0.0

    def to_dict(self) -> dict[str, Any]:
        """Serialize metrics to a plain dict for logging/reporting."""
        return {
            "elapsed_seconds": round(self.elapsed_seconds, 2),
            "records_extracted": self.records_extracted,
            "records_validated": dict(self.records_validated),
            "records_transformed": self.records_transformed,
            "records_loaded": self.records_loaded,
            "total_errors": self.total_errors,
            "error_rate": round(self.error_rate, 4),
            "dlq_count": self.dlq_count,
            "errors_by_stage": dict(self.errors_by_stage),
            "latency_by_stage": {k: round(v, 2) for k, v in self.latency_by_stage.items()},
        }


class _StageTimer:
    """Context manager that records elapsed time for a stage."""

    def __init__(self, metrics: PipelineMetrics, stage_name: str) -> None:
        self.metrics = metrics
        self.stage_name = stage_name
        self.start: float = 0.0

    def __enter__(self) -> "_StageTimer":
        self.start = time.time()
        return self

    def __exit__(self, *args: Any) -> None:
        elapsed = time.time() - self.start
        self.metrics.latency_by_stage[self.stage_name] = elapsed


# ---------------------------------------------------------------------------
# Checkpoint tracking
# ---------------------------------------------------------------------------


class CheckpointTracker:
    """Tracks completed pipeline stages for a given correlation ID.

    Used for resumability: if a pipeline is interrupted, checkpoints
    tell us which stages have already completed.
    """

    def __init__(self, correlation_id: str, base_path: str = "logs/checkpoints") -> None:
        self.correlation_id = correlation_id
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        self._filepath = self.base_path / f"checkpoint_{correlation_id}.json"
        self._state: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if self._filepath.exists():
            try:
                with open(self._filepath, encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, OSError):
                return {}
        return {}

    def save(self) -> None:
        """Persist current checkpoint state to disk."""
        with open(self._filepath, "w", encoding="utf-8") as f:
            json.dump(self._state, f, indent=2, default=str)

    def complete_stage(self, stage: str, metadata: Optional[dict[str, Any]] = None) -> None:
        """Mark a stage as completed."""
        self._state[stage] = {
            "status": "completed",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "metadata": metadata or {},
        }
        self.save()

    def is_stage_completed(self, stage: str) -> bool:
        """Check if a stage has already been completed."""
        entry = self._state.get(stage)
        return entry is not None and entry.get("status") == "completed"

    def get_completed_stages(self) -> list[str]:
        """Return list of all completed stages."""
        return [s for s, v in self._state.items() if v.get("status") == "completed"]

    def reset(self) -> None:
        """Clear all checkpoint data for this run."""
        self._state = {}
        self.save()
        if self._filepath.exists():
            self._filepath.unlink()

    @property
    def filepath(self) -> Path:
        return self._filepath


# ---------------------------------------------------------------------------
# Source-relative path resolver
# ---------------------------------------------------------------------------


def resolve_path(path: str, base_dir: Optional[str] = None) -> str:
    """Resolve a potentially-relative path.

    If *path* is absolute, return as-is.
    If *base_dir* is given, join relative to it; otherwise return relative.
    """
    p = Path(path)
    if p.is_absolute():
        return str(p)
    if base_dir:
        return str(Path(base_dir) / p)
    return str(p)
