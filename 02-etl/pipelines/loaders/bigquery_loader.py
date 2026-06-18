"""BigQuery / SQLite mock loader for the ETL pipeline.

When GCP is not available, this loader uses SQLite as a BigQuery mock.
In production, the same interface would use the ``google-cloud-bigquery`` client.

The SQLite mock creates tables on the fly and inserts records, simulating
the BigQuery ingestion workflow.
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Optional

import polars as pl

from pipelines.loaders.base import Loader
from pipelines.utils import get_logger


class BigQueryLoader(Loader):
    """Load data into BigQuery (or SQLite mock locally).

    In ``local`` mode, uses SQLite to simulate BigQuery tables.
    In ``production`` mode, would use the BigQuery Storage Write API.

    Auto-creates tables based on the DataFrame schema.
    """

    def __init__(
        self,
        mode: str = "local",
        db_path: str = "data/bigquery_mock.db",
        project_id: str = "your-project-id",
        dataset: str = "ecommerce",
        location: str = "US",
        create_disposition: str = "CREATE_IF_NEEDED",
        write_disposition: str = "WRITE_APPEND",
    ) -> None:
        """
        Args:
            mode: 'local' (SQLite mock) or 'production' (real BigQuery).
            db_path: SQLite database file path (local mode only).
            project_id: GCP project ID (production mode).
            dataset: BigQuery dataset name.
            location: BigQuery data location.
            create_disposition: BigQuery table creation behavior.
            write_disposition: BigQuery write behavior.
        """
        self._mode = mode
        self._db_path = db_path
        self._project_id = project_id
        self._dataset = dataset
        self._location = location
        self._create_disposition = create_disposition
        self._write_disposition = write_disposition
        self.logger = get_logger("bigquery_loader")

    @property
    def name(self) -> str:
        return "bigquery"

    def _get_connection(self) -> sqlite3.Connection:
        """Get a SQLite connection (local mode)."""
        path = Path(self._db_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path))
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _polars_type_to_sqlite(self, dtype: pl.DataType) -> str:
        """Map Polars dtype to SQLite column type."""
        type_str = str(dtype).lower()
        if "int" in type_str:
            return "INTEGER"
        if "float" in type_str or "decimal" in type_str:
            return "REAL"
        if "bool" in type_str:
            return "INTEGER"  # SQLite has no native boolean
        if "date" in type_str or "datetime" in type_str:
            return "TEXT"
        return "TEXT"

    def _create_table(
        self,
        conn: sqlite3.Connection,
        table_name: str,
        schema: dict[str, pl.DataType],
    ) -> None:
        """Create a SQLite table matching the Polars schema."""
        col_defs = [
            f'"{col}" {self._polars_type_to_sqlite(dtype)}'
            for col, dtype in schema.items()
        ]
        if col_defs:
            col_defs.append('"_loaded_at" TEXT DEFAULT (datetime("now"))')

        create_sql = (
            f'CREATE TABLE IF NOT EXISTS "{table_name}" (\n'
            + ",\n".join(f"  {cd}" for cd in col_defs)
            + "\n);"
        )

        conn.execute(create_sql)
        conn.commit()

    def load(self, df: pl.DataFrame, destination: Optional[str] = None, **kwargs: Any) -> int:
        """Load DataFrame to BigQuery (or SQLite mock).

        Args:
            df: DataFrame to load.
            destination: Table name. Defaults to entity name from kwargs or 'data'.
            **kwargs: May include 'entity' for table name.

        Returns:
            Number of rows inserted.
        """
        if df.height == 0:
            self.logger.warning("[bigquery] Empty DataFrame — nothing to load")
            return 0

        table_name = destination or kwargs.get("entity", "data")
        records = df.height

        if self._mode == "local":
            return self._load_sqlite(df, table_name)
        else:
            self.logger.info(
                "[bigquery] Production mode: would load %d records to %s.%s.%s",
                records,
                self._project_id,
                self._dataset,
                table_name,
            )
            # In production, this would call:
            #   from google.cloud import bigquery
            #   client = bigquery.Client(project=self._project_id)
            #   job = client.load_table_from_dataframe(df.to_pandas(), ...)
            return records

    def _load_sqlite(self, df: pl.DataFrame, table_name: str) -> int:
        """Insert DataFrame into a SQLite table (BigQuery mock)."""
        conn = self._get_connection()
        try:
            # Build schema from DataFrame
            schema = {col: df[col].dtype for col in df.columns}
            self._create_table(conn, table_name, schema)

            # Convert Polars to list of tuples
            records = df.rows()

            # Build INSERT statement
            columns = [f'"{c}"' for c in df.columns]
            placeholders = ", ".join(["?"] * len(columns))
            insert_sql = (
                f'INSERT INTO "{table_name}" ({", ".join(columns)}) '
                f"VALUES ({placeholders})"
            )

            # Convert Polars values to Python native
            processed_records = []
            row_schema = {col: df[col].dtype for col in df.columns}

            for record in records:
                processed_row = []
                for i, col in enumerate(df.columns):
                    val = record[i]
                    dtype = row_schema[col]
                    # Handle special types
                    if val is None:
                        processed_row.append(None)
                    elif isinstance(val, (pl.Series,)):
                        processed_row.append(str(val))
                    else:
                        processed_row.append(val)
                processed_records.append(tuple(processed_row))

            # Batch insert
            conn.executemany(insert_sql, processed_records)
            conn.commit()

            self.logger.info(
                "[bigquery] Inserted %d records into SQLite table '%s'",
                len(processed_records),
                table_name,
            )
            return len(processed_records)

        except sqlite3.Error as exc:
            self.logger.error("[bigquery] SQLite insert error: %s", exc)
            raise
        finally:
            conn.close()
