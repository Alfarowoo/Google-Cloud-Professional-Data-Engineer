"""Parquet file loader for the ETL pipeline.

Writes DataFrames to partitioned Parquet files in the data lake.
Supports date-based partitioning, Snappy compression, and append/overwrite modes.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

import polars as pl

from pipelines.loaders.base import Loader
from pipelines.utils import get_logger


class ParquetLoader(Loader):
    """Load DataFrames to partitioned Parquet files.

    Partitions by a specified column (e.g. ``date``) to create a
    Hive-style directory structure::

        output_dir/
        ├── date=2026-01-15/
        │   └── part-00000.snappy.parquet
        └── date=2026-01-16/
            └── part-00000.snappy.parquet
    """

    def __init__(
        self,
        output_dir: str = "../01-data-lake/raw",
        partition_by: Optional[str] = "date",
        compression: str = "snappy",
        mode: str = "append",
        max_rows_per_file: int = 500_000,
    ) -> None:
        """
        Args:
            output_dir: Base output directory for Parquet files.
            partition_by: Column name to partition by (None for no partitioning).
            compression: Compression codec (snappy, gzip, lz4, zstd).
            mode: 'append' or 'overwrite'.
            max_rows_per_file: Maximum rows per Parquet file before splitting.
        """
        self._output_dir = output_dir
        self._partition_by = partition_by
        self._compression = compression
        self._mode = mode
        self._max_rows_per_file = max_rows_per_file
        self.logger = get_logger("parquet_loader")

    @property
    def name(self) -> str:
        return "parquet"

    def load(self, df: pl.DataFrame, destination: Optional[str] = None, **kwargs: Any) -> int:
        """Write the DataFrame to partitioned Parquet files.

        Args:
            df: DataFrame to write.
            destination: Optional subdirectory override (defaults to ``output_dir``).
            **kwargs: Extra keyword arguments for ``pl.DataFrame.write_parquet``.

        Returns:
            Number of records written.
        """
        if df.height == 0:
            self.logger.warning("[parquet] Empty DataFrame — nothing to load")
            return 0

        base_path = Path(destination) if destination else Path(self._output_dir)
        base_path.mkdir(parents=True, exist_ok=True)

        # Determine the subdirectory name (entity type)
        entity_name = kwargs.get("entity", "data")
        entity_path = base_path / entity_name
        entity_path.mkdir(parents=True, exist_ok=True)

        partition_col = self._partition_by or kwargs.get("partition_by")
        records_written = 0

        if partition_col and partition_col in df.columns:
            # Write partitioned by unique values of the partition column
            for part_value, group_df in df.group_by(partition_col, maintain_order=True):
                part_str = str(part_value[0]) if isinstance(part_value, tuple) else str(part_value)
                part_dir = entity_path / f"{partition_col}={part_str}"
                part_dir.mkdir(parents=True, exist_ok=True)

                part_df = group_df.drop(partition_col) if partition_col in group_df.columns else group_df
                records_written += self._write_partition(part_df, part_dir, **kwargs)
        else:
            # No partitioning — write everything to one directory
            records_written = self._write_partition(df, entity_path, **kwargs)

        self.logger.info(
            "[parquet] Loaded %d records to %s (compression=%s)",
            records_written,
            entity_path,
            self._compression,
        )
        return records_written

    def _write_partition(self, df: pl.DataFrame, directory: Path, **kwargs: Any) -> int:
        """Write a single partition's data to Parquet file(s)."""
        total = df.height
        if total == 0:
            return 0

        # Write in chunks if needed
        for chunk_idx, start in enumerate(range(0, total, self._max_rows_per_file)):
            end = min(start + self._max_rows_per_file, total)
            chunk = df.slice(start, end - start)

            filepath = directory / f"part-{chunk_idx:04d}.snappy.parquet"

            # Check if file exists for append mode
            if self._mode == "append" and filepath.exists():
                self.logger.info("[parquet] Appending to existing file: %s", filepath)

            chunk.write_parquet(
                str(filepath),
                compression=self._compression,
                statistics=True,
                row_group_size=chunk.height,
            )

        return total
