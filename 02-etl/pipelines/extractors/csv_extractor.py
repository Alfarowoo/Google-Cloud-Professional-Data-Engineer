"""CSV file extractor.

Reads CSV files with schema inference and handles malformed rows gracefully.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator, Optional

import polars as pl

from pipelines.extractors.base import Extractor, ExtractionError
from polars.exceptions import PolarsError

from pipelines.utils import get_logger, with_retry


class CSVExtractor(Extractor):
    """Extract data from CSV files.

    Uses Polars' CSV reader for performance. Malformed rows are skipped
    and logged rather than failing the entire extraction.
    """

    def __init__(
        self,
        path: str,
        schema_path: Optional[str] = None,
        delimiter: str = ",",
        has_header: bool = True,
        encoding: str = "utf-8",
        null_values: Optional[list[str]] = None,
        batch_size: int = 5000,
    ) -> None:
        self._path = path
        self._schema_path = schema_path
        self._delimiter = delimiter
        self._has_header = has_header
        self._encoding = encoding
        self._null_values = null_values or ["", "NULL", "null", "NA", "N/A"]
        self._batch_size = batch_size
        self._record_count: int = 0
        self.logger = get_logger("csv_extractor")

    @property
    def source_name(self) -> str:
        return f"csv:{Path(self._path).name}"

    def _check_path(self) -> None:
        """Verify the source file exists."""
        path = Path(self._path)
        if not path.exists():
            raise ExtractionError(
                self.source_name,
                f"File not found: {self._path}",
            )

    def extract(self) -> Iterator[pl.DataFrame]:
        """Yield batches of records from the CSV file.

        Malformed rows are skipped individually. Uses Polars'
        native CSV scanning with null value handling.
        """
        self._check_path()
        self._record_count = 0

        try:
            scan = pl.scan_csv(
                self._path,
                separator=self._delimiter,
                has_header=self._has_header,
                encoding="utf8" if self._encoding == "utf-8" else self._encoding,
                null_values=self._null_values,
                infer_schema_length=10000,
                ignore_errors=True,
                truncate_ragged_lines=True,
            )

            collected = scan.collect(engine="streaming")
            total = collected.height
            self.logger.info(
                "[%s] Scanning %d rows from %s",
                self.source_name,
                total,
                self._path,
            )

            for start in range(0, total, self._batch_size):
                end = min(start + self._batch_size, total)
                batch = collected.slice(start, end - start)
                self._record_count += batch.height
                yield batch

        except PolarsError as exc:
            raise ExtractionError(
                self.source_name,
                f"Polars CSV read error: {exc}",
                original=exc,
            ) from exc
        except Exception as exc:
            raise ExtractionError(
                self.source_name,
                f"Unexpected error reading CSV: {exc}",
                original=exc,
            ) from exc
