"""JSON file extractor.

Reads newline-delimited JSON (JSON Lines) files and handles nested
structures via Polars' json_decode or manual flattening.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator, Optional

import polars as pl

from pipelines.extractors.base import Extractor, ExtractionError
from pipelines.utils import get_logger


class JSONExtractor(Extractor):
    """Extract data from JSON files (newline-delimited by default).

    Supports:
      - Newline-delimited JSON (JSON Lines, one JSON object per line).
      - Single JSON array file (all records in one array).
      - Flattening of nested fields using dot notation.
    """

    def __init__(
        self,
        path: str,
        newline_delimited: bool = True,
        encoding: str = "utf-8",
        flatten_nested: bool = True,
        batch_size: int = 5000,
    ) -> None:
        self._path = path
        self._newline_delimited = newline_delimited
        self._encoding = encoding
        self._flatten_nested = flatten_nested
        self._batch_size = batch_size
        self._record_count: int = 0
        self.logger = get_logger("json_extractor")

    @property
    def source_name(self) -> str:
        return f"json:{Path(self._path).name}"

    def _read_all_records(self) -> list[dict[str, Any]]:
        """Read and parse the JSON file, returning a list of dict records."""
        path = Path(self._path)
        if not path.exists():
            raise ExtractionError(
                self.source_name,
                f"File not found: {self._path}",
            )

        try:
            raw = path.read_text(encoding=self._encoding)
        except Exception as exc:
            raise ExtractionError(
                self.source_name,
                f"Cannot read file: {exc}",
                original=exc,
            ) from exc

        try:
            if self._newline_delimited:
                records: list[dict[str, Any]] = []
                for line_num, line in enumerate(raw.splitlines(), start=1):
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        records.append(json.loads(stripped))
                    except json.JSONDecodeError as exc:
                        self.logger.warning(
                            "[%s] Skipping malformed JSON line %d: %s",
                            self.source_name,
                            line_num,
                            exc,
                        )
                return records
            else:
                data = json.loads(raw)
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    return [data]
                raise ExtractionError(
                    self.source_name,
                    f"Unexpected JSON structure: expected array or object, got {type(data).__name__}",
                )
        except json.JSONDecodeError as exc:
            raise ExtractionError(
                self.source_name,
                f"JSON parse error: {exc}",
                original=exc,
            ) from exc

    def _flatten_record(self, record: dict[str, Any], prefix: str = "") -> dict[str, Any]:
        """Flatten nested dicts using dot notation.

        Example: {"user": {"name": "Alice"}} → {"user.name": "Alice"}
        """
        flat: dict[str, Any] = {}
        for key, value in record.items():
            new_key = f"{prefix}.{key}" if prefix else key
            if isinstance(value, dict) and self._flatten_nested:
                flat.update(self._flatten_record(value, new_key))
            elif isinstance(value, list) and self._flatten_nested:
                # Store lists as JSON strings to avoid exploding rows
                flat[new_key] = json.dumps(value, default=str)
            else:
                flat[new_key] = value
        return flat

    def extract(self) -> Iterator[pl.DataFrame]:
        """Yield batches of records from the JSON file."""
        self._record_count = 0
        records = self._read_all_records()
        total = len(records)
        self.logger.info(
            "[%s] Found %d records in %s",
            self.source_name,
            total,
            self._path,
        )

        if self._flatten_nested:
            self.logger.info("[%s] Flattening nested structures", self.source_name)
            records = [self._flatten_record(r) for r in records]

        for start in range(0, total, self._batch_size):
            end = min(start + self._batch_size, total)
            batch_records = records[start:end]
            try:
                batch = pl.DataFrame(batch_records, infer_schema_length=len(batch_records))
            except Exception as exc:
                self.logger.error(
                    "[%s] Failed to convert batch to Polars DataFrame: %s",
                    self.source_name,
                    exc,
                )
                # Attempt to salvage by forcing all-null for missing columns
                # Build from a list of Series
                if not batch_records:
                    continue
                all_keys = sorted({k for r in batch_records for k in r})
                series_list = []
                for key in all_keys:
                    values = [r.get(key) for r in batch_records]
                    series_list.append(pl.Series(key, values))
                batch = pl.DataFrame(series_list) if series_list else pl.DataFrame()

            self._record_count += batch.height
            yield batch
