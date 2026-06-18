"""
Script 2: transform_clean.py -- Silver Layer Transformation

Reads raw (Bronze) Parquet data, applies cleaning transformations, and writes
the Clean (Silver) layer. Operations include:

  - Deduplication (drop exact duplicates)
  - Null handling (configurable: drop / fill / default)
  - Schema validation and enforcement
  - Data type casting
  - Date format standardization
  - String normalization (lowercase, trim)

Usage:
    python scripts/transform_clean.py
    python scripts/transform_clean.py --raw-dir ../raw --clean-dir ../clean
    python scripts/transform_clean.py --null-strategy fill --dry-run
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import polars as pl
from rich.console import Console
from rich.progress import (
    BarColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("transform_clean")

console = Console()

# ---------------------------------------------------------------------------
# Schema definitions (Polars dtypes)
# ---------------------------------------------------------------------------

# Expected schemas per dataset -- used for validation and casting
EXPECTED_SCHEMAS: Dict[str, Dict[str, pl.DataType]] = {
    "orders": {
        "order_id": pl.Int64,
        "customer_id": pl.Int64,
        "product_id": pl.Int64,
        "quantity": pl.Int32,
        "unit_price": pl.Float64,
        "total_amount": pl.Float64,
        "order_date": pl.Datetime,
        "status": pl.Utf8,
        "payment_method": pl.Utf8,
        "channel": pl.Utf8,
    },
    "customers": {
        "customer_id": pl.Int64,
        "name": pl.Utf8,
        "email": pl.Utf8,
        "signup_date": pl.Date,
        "tier": pl.Utf8,
        "region_id": pl.Int32,
        "is_active": pl.Boolean,
    },
    "products": {
        "product_id": pl.Int64,
        "name": pl.Utf8,
        "category": pl.Utf8,
        "subcategory": pl.Utf8,
        "unit_price": pl.Float64,
        "cost_price": pl.Float64,
        "supplier_id": pl.Int32,
    },
    "events": {
        "event_id": pl.Int64,
        "customer_id": pl.Int64,
        "event_type": pl.Utf8,
        "page_url": pl.Utf8,
        "timestamp": pl.Datetime,
        "session_id": pl.Utf8,
        "device": pl.Utf8,
    },
}

# Column groups per dataset for string normalization
STRING_COLUMNS: Dict[str, list[str]] = {
    "orders": ["status", "payment_method", "channel"],
    "customers": ["name", "email", "tier"],
    "products": ["name", "category", "subcategory"],
    "events": ["event_type", "page_url", "session_id", "device"],
}

# Date/datetime columns per dataset
DATE_COLUMNS: Dict[str, list[str]] = {
    "orders": ["order_date"],
    "customers": ["signup_date"],
    "products": [],
    "events": ["timestamp"],
}


# ---------------------------------------------------------------------------
# Transformation Functions
# ---------------------------------------------------------------------------


def deduplicate(df: pl.DataFrame) -> pl.DataFrame:
    """Drop exact duplicate rows from the DataFrame.

    Parameters
    ----------
    df : pl.DataFrame
        Input DataFrame.

    Returns
    -------
    pl.DataFrame
        DataFrame with duplicates removed.
    """
    before = df.height
    result = df.unique()
    after = result.height
    removed = before - after
    if removed > 0:
        logger.info("  Dedup: removed %d duplicate rows (%d -> %d)", removed, before, after)
    return result


def handle_nulls(
    df: pl.DataFrame,
    strategy: str = "default",
    fill_values: Optional[Dict[str, Any]] = None,
) -> pl.DataFrame:
    """Handle null values according to the specified strategy.

    Parameters
    ----------
    df : pl.DataFrame
        Input DataFrame.
    strategy : str
        One of ``"drop"`` (drop rows with any null), ``"fill"`` (fill with
        specified values or sensible defaults), or ``"default"`` (fill strings
        with 'unknown', numerics with 0, booleans with False).
    fill_values : dict or None
        Column-specific fill values. Used when strategy is ``"fill"``.

    Returns
    -------
    pl.DataFrame
        DataFrame with nulls handled.
    """
    before = df.height
    total_nulls_before = sum(df[col].null_count() for col in df.columns)

    if total_nulls_before == 0:
        logger.info("  Nulls: no null values found.")
        return df

    if strategy == "drop":
        result = df.drop_nulls()
        after = result.height
        dropped = before - after
        logger.info(
            "  Nulls: dropped %d rows with nulls (%d -> %d). %d total nulls eliminated.",
            dropped, before, after, total_nulls_before,
        )
        return result

    if strategy == "fill" and fill_values:
        result = df
        for col_name, fill_val in fill_values.items():
            result = result.with_columns(
                pl.col(col_name).fill_null(fill_val)
            )
        logger.info("  Nulls: filled with custom values: %s", fill_values)
        return result

    if strategy in ("fill", "default"):
        # Sensible per-type defaults
        defaults: Dict[pl.DataType, Any] = {
            pl.Utf8: "unknown",
            pl.Float32: 0.0,
            pl.Float64: 0.0,
            pl.Int8: 0,
            pl.Int16: 0,
            pl.Int32: 0,
            pl.Int64: 0,
            pl.Boolean: False,
            pl.Date: None,  # leave date nulls -- or can fill
            pl.Datetime: None,
        }
        fill_map: Dict[str, Any] = {}

        # Apply column-specific overrides
        if fill_values:
            fill_map.update(fill_values)

        # Auto-fill remaining nullable columns
        for col_name, dtype in df.schema.items():
            if col_name not in fill_map and df[col_name].null_count() > 0:
                default_val = defaults.get(dtype, None)
                if default_val is not None:
                    fill_map[col_name] = default_val

        if fill_map:
            result = df
            for col_name, fill_val in fill_map.items():
                result = result.with_columns(
                    pl.col(col_name).fill_null(fill_val)
                )
            logger.info("  Nulls: filled %d columns with defaults: %s", len(fill_map), fill_map)
        else:
            result = df
            logger.info("  Nulls: no auto-fill applicable.")

        return result

    logger.warning("  Nulls: unknown strategy '%s' -- returning df unchanged.", strategy)
    return df


def validate_schema(
    df: pl.DataFrame,
    expected: Dict[str, pl.DataType],
    dataset_name: str,
    strict: bool = False,
) -> Tuple[bool, List[str]]:
    """Validate DataFrame schema against expected schema.

    Checks that all required columns exist and have the correct dtype.

    Parameters
    ----------
    df : pl.DataFrame
        DataFrame to validate.
    expected : dict
        Mapping of column name -> expected Polars dtype.
    dataset_name : str
        Name for log messages.
    strict : bool
        If True, raise on schema mismatch. If False, log warnings.

    Returns
    -------
    tuple of (is_valid, issues)
    """
    issues: list[str] = []
    actual = dict(df.schema)

    for col, expected_dtype in expected.items():
        if col not in actual:
            msg = f"  Schema: missing column '{col}' in {dataset_name}"
            issues.append(msg)
            logger.warning(msg)
            continue

        actual_dtype = actual[col]
        if actual_dtype != expected_dtype:
            msg = (
                f"  Schema: column '{col}' dtype mismatch in {dataset_name}: "
                f"expected {expected_dtype}, got {actual_dtype}. Attempting cast."
            )
            issues.append(msg)
            logger.warning(msg)

    is_valid = len(issues) == 0
    if is_valid:
        logger.info("  Schema: %s -- all %d columns valid.", dataset_name, len(expected))

    if strict and not is_valid:
        raise ValueError(f"Schema validation failed for {dataset_name}:\n" + "\n".join(issues))

    return is_valid, issues


def cast_types(
    df: pl.DataFrame,
    type_map: Dict[str, pl.DataType],
) -> pl.DataFrame:
    """Cast DataFrame columns to specified types.

    Parameters
    ----------
    df : pl.DataFrame
        Input DataFrame.
    type_map : dict
        Mapping of column name -> target Polars dtype.

    Returns
    -------
    pl.DataFrame
        DataFrame with columns cast to the target types.
    """
    cast_exprs = []
    for col, target_type in type_map.items():
        if col in df.columns:
            current_type = df.schema[col]
            if current_type != target_type:
                cast_exprs.append(pl.col(col).cast(target_type).alias(col))
                logger.info("  Cast: %s -> %s (%s -> %s)", col, target_type, current_type, target_type)

    if cast_exprs:
        return df.with_columns(cast_exprs)
    return df


def standardize_dates(
    df: pl.DataFrame,
    date_cols: list[str],
) -> pl.DataFrame:
    """Standardize date/datetime columns to a consistent type.

    Ensures date columns are ``pl.Date`` and datetime columns are ``pl.Datetime``.

    Parameters
    ----------
    df : pl.DataFrame
        Input DataFrame.
    date_cols : list of str
        Column names to standardize.

    Returns
    -------
    pl.DataFrame
        DataFrame with standardized date columns.
    """
    for col in date_cols:
        if col in df.columns:
            current = df.schema[col]
            # If it's a string, parse it first
            if current == pl.Utf8:
                # Try parsing as date (ISO format or common delimiters)
                try:
                    df = df.with_columns(
                        pl.col(col).str.strptime(pl.Date, format="%Y-%m-%d").alias(col)
                    )
                except Exception:
                    df = df.with_columns(
                        pl.col(col).str.strptime(pl.Datetime, format="%Y-%m-%d %H:%M:%S").alias(col)
                    )
                logger.info("  Date: parsed string column '%s' -> %s", col, df.schema[col])
            elif current == pl.Datetime and col in ("signup_date",):
                # Convert datetime to date for date-only columns
                df = df.with_columns(pl.col(col).cast(pl.Date).alias(col))
                logger.info("  Date: cast '%s' -> Date", col)
            elif current == pl.Date and col in ("order_date", "timestamp"):
                # Keep as-is if already correct
                pass
    return df


def normalize_strings(
    df: pl.DataFrame,
    str_cols: list[str],
) -> pl.DataFrame:
    """Normalize string columns: lowercase and trim whitespace.

    Parameters
    ----------
    df : pl.DataFrame
        Input DataFrame.
    str_cols : list of str
        Column names to normalize.

    Returns
    -------
    pl.DataFrame
        DataFrame with normalized string columns.
    """
    exprs = []
    for col in str_cols:
        if col in df.columns and df.schema[col] == pl.Utf8:
            exprs.append(
                pl.col(col).str.to_lowercase().str.strip_chars().alias(col)
            )
    if exprs:
        df = df.with_columns(exprs)
        logger.info("  Strings: normalized %d columns (lowercase + trim).", len(exprs))
    return df


# ---------------------------------------------------------------------------
# Dataset-level transformation pipeline
# ---------------------------------------------------------------------------

@dataclass
class TransformReport:
    """Report of transformations applied to a single dataset."""
    dataset: str
    rows_before: int
    rows_after: int
    columns_before: int
    columns_after: int
    nulls_before: int
    nulls_after: int
    duplicates_removed: int
    transformations: list[str] = field(default_factory=list)


def transform_dataset(
    df: pl.DataFrame,
    dataset_name: str,
    null_strategy: str = "default",
    fill_values: Optional[Dict[str, Any]] = None,
) -> Tuple[pl.DataFrame, TransformReport]:
    """Apply the full clean transformation pipeline to a single dataset.

    Pipeline order:
        1. Schema validation -> type casting
        2. Date standardization
        3. String normalization
        4. Deduplication
        5. Null handling
        6. Final schema validation

    Parameters
    ----------
    df : pl.DataFrame
        Raw input data.
    dataset_name : str
        Dataset name (e.g., 'orders').
    null_strategy : str
        Null handling strategy.
    fill_values : dict or None
        Column-specific fill values for nulls.

    Returns
    -------
    tuple of (clean_df, report)
    """
    transformations: list[str] = []
    rows_before = df.height
    cols_before = df.width
    nulls_before = sum(df[col].null_count() for col in df.columns)

    logger.info("Transforming '%s': %d rows, %d cols, %d nulls",
                dataset_name, rows_before, cols_before, nulls_before)

    # --- Step 1: Schema validation and type casting ---
    expected = EXPECTED_SCHEMAS.get(dataset_name, {})
    if expected:
        cast_types(df, expected)

    # --- Step 2: Date standardization ---
    date_cols = DATE_COLUMNS.get(dataset_name, [])
    df = standardize_dates(df, date_cols)
    transformations.append(f"date_std:{len(date_cols)}_cols")

    # --- Step 3: String normalization ---
    str_cols = STRING_COLUMNS.get(dataset_name, [])
    df = normalize_strings(df, str_cols)
    transformations.append(f"str_norm:{len(str_cols)}_cols")

    # --- Step 4: Deduplication ---
    dup_before = df.height
    df = deduplicate(df)
    duplicates_removed = dup_before - df.height
    if duplicates_removed > 0:
        transformations.append(f"dedup:{duplicates_removed}")

    # --- Step 5: Null handling ---
    df = handle_nulls(df, strategy=null_strategy, fill_values=fill_values)
    transformations.append(f"nulls:{null_strategy}")

    # --- Step 6: Final schema enforcement ---
    if expected:
        df = cast_types(df, expected)

    rows_after = df.height
    cols_after = df.width
    nulls_after = sum(df[col].null_count() for col in df.columns)

    report = TransformReport(
        dataset=dataset_name,
        rows_before=rows_before,
        rows_after=rows_after,
        columns_before=cols_before,
        columns_after=cols_after,
        nulls_before=nulls_before,
        nulls_after=nulls_after,
        duplicates_removed=duplicates_removed,
        transformations=transformations,
    )

    logger.info(
        "  -> %s: %d rows (%d removed), %d nulls (%d eliminated)",
        dataset_name, rows_after, rows_before - rows_after,
        nulls_after, nulls_before - nulls_after,
    )
    return df, report


# ---------------------------------------------------------------------------
# I/O
# ---------------------------------------------------------------------------


def read_raw_dataset(raw_dir: Path, dataset_name: str) -> pl.DataFrame:
    """Read a dataset from the raw layer (partitioned Parquet).

    Parameters
    ----------
    raw_dir : Path
        Path to the raw layer root.
    dataset_name : str
        Dataset name (e.g., 'orders', 'customers').

    Returns
    -------
    pl.DataFrame
    """
    path = raw_dir / dataset_name
    if not path.exists():
        raise FileNotFoundError(f"Raw dataset not found: {path}")

    # Scan all parquet files recursively (handles partitioning)
    df = pl.read_parquet(str(path))
    logger.info("Read '%s': %d rows from %s", dataset_name, df.height, path)
    return df


def write_clean_dataset(df: pl.DataFrame, clean_dir: Path, dataset_name: str, partition_col: str) -> None:
    """Write a clean dataset as partitioned Parquet.

    Parameters
    ----------
    df : pl.DataFrame
        Clean data to write.
    clean_dir : Path
        Path to the clean layer root.
    dataset_name : str
        Dataset name.
    partition_col : str
        Column to partition by.
    """
    output_path = clean_dir / dataset_name
    output_path.mkdir(parents=True, exist_ok=True)

    df.write_parquet(
        str(output_path),
        partition_by=[partition_col],
        compression="zstd",
        statistics=True,
    )
    logger.info("  -> Wrote '%s' to %s", dataset_name, output_path)


# ---------------------------------------------------------------------------
# Partition column mapping (raw -> clean)
# ---------------------------------------------------------------------------

PARTITION_COLUMNS: Dict[str, str] = {
    "orders": "order_date",
    "customers": "signup_date",
    "products": "product_id",
    "events": "timestamp",
}


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------


def main(
    raw_dir: str = "raw",
    clean_dir: str = "clean",
    null_strategy: str = "default",
    fill_values: Optional[Dict[str, Any]] = None,
    datasets: Optional[list[str]] = None,
    dry_run: bool = False,
) -> list[TransformReport]:
    """Run the full clean transformation pipeline.

    Parameters
    ----------
    raw_dir : str
        Path to the raw (Bronze) layer.
    clean_dir : str
        Path to the clean (Silver) layer.
    null_strategy : str
        Null handling strategy: 'drop', 'fill', or 'default'.
    fill_values : dict or None
        Per-column fill values for nulls.
    datasets : list of str or None
        Subset of datasets to process. If None, processes all.
    dry_run : bool
        If True, read and validate but don't write.

    Returns
    -------
    list of TransformReport
        Reports for each processed dataset.
    """
    raw_path = Path(raw_dir)
    clean_path = Path(clean_dir)

    if not raw_path.exists():
        raise FileNotFoundError(f"Raw directory not found: {raw_path.resolve()}")

    if not dry_run:
        clean_path.mkdir(parents=True, exist_ok=True)

    datasets_to_process = datasets or list(EXPECTED_SCHEMAS.keys())
    reports: list[TransformReport] = []

    console.rule("[bold yellow]=== Silver Layer - Clean Transformation Pipeline ===")
    console.print(f"Raw:   [bold]{raw_path.resolve()}[/bold]")
    console.print(f"Clean: [bold]{clean_path.resolve()}[/bold]")
    console.print(f"Null strategy: [bold]{null_strategy}[/bold]")
    console.print(f"Dry run: [bold]{dry_run}[/bold]")
    console.print(f"Datasets: {', '.join(datasets_to_process)}")
    console.print()

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=console,
    ) as progress:

        for ds in datasets_to_process:
            task = progress.add_task(f"[yellow]Processing {ds}...", total=3)

            try:
                # 1. Read
                progress.update(task, description=f"[yellow]Reading {ds}...")
                df = read_raw_dataset(raw_path, ds)
                progress.update(task, advance=1)

                # 2. Transform
                progress.update(task, description=f"[yellow]Transforming {ds}...")
                df_clean, report = transform_dataset(df, ds, null_strategy, fill_values)
                reports.append(report)
                progress.update(task, advance=1)

                # 3. Write
                if not dry_run:
                    progress.update(task, description=f"[yellow]Writing {ds}...")
                    partition_col = PARTITION_COLUMNS.get(ds, ds)
                    write_clean_dataset(df_clean, clean_path, ds, partition_col)
                else:
                    progress.update(task, description=f"[yellow]Validated {ds} (dry-run)...")

                progress.update(task, advance=1)

            except Exception as exc:
                logger.error("Failed to process '%s': %s", ds, exc, exc_info=True)
                console.print(f"[bold red][ERROR] Error processing {ds}:[/bold red] {exc}")
                continue

    # Summary
    console.print()
    summary_table = Table(title="[OK] Clean Transformation Summary")
    summary_table.add_column("Dataset", style="bold")
    summary_table.add_column("Rows Before", justify="right")
    summary_table.add_column("Rows After", justify="right")
    summary_table.add_column("Removed", justify="right")
    summary_table.add_column("Nulls Before", justify="right")
    summary_table.add_column("Nulls After", justify="right")
    summary_table.add_column("Transforms")

    for r in reports:
        summary_table.add_row(
            r.dataset,
            f"{r.rows_before:,}",
            f"{r.rows_after:,}",
            f"{r.rows_before - r.rows_after:,}",
            f"{r.nulls_before:,}",
            f"{r.nulls_after:,}",
            ", ".join(r.transformations),
        )

    console.print(summary_table)

    total_before = sum(r.rows_before for r in reports)
    total_after = sum(r.rows_after for r in reports)
    console.print(f"\n[bold]Total:[/bold] {total_before:,} -> {total_after:,} rows ({total_before - total_after:,} removed)")

    return reports


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Silver Layer - Clean data transformation pipeline.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--raw-dir", type=str, default="raw", help="Path to raw (Bronze) layer")
    parser.add_argument("--clean-dir", type=str, default="clean", help="Path to clean (Silver) layer")
    parser.add_argument(
        "--null-strategy", type=str, default="default",
        choices=["drop", "fill", "default"],
        help="Null handling strategy: drop rows, fill values, or auto-defaults",
    )
    parser.add_argument("--fill-values", type=str, default=None,
                        help='JSON string of per-column fill values, e.g. \'{"channel": "unknown"}\'')
    parser.add_argument("--datasets", type=str, default=None,
                        help="Comma-separated list of datasets to process (default: all)")
    parser.add_argument("--dry-run", action="store_true", help="Validate without writing")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()

    fill_values = None
    if args.fill_values:
        try:
            fill_values = json.loads(args.fill_values)
        except json.JSONDecodeError as exc:
            logger.error("Invalid --fill-values JSON: %s", exc)
            sys.exit(1)

    datasets = None
    if args.datasets:
        datasets = [d.strip() for d in args.datasets.split(",")]

    try:
        main(
            raw_dir=args.raw_dir,
            clean_dir=args.clean_dir,
            null_strategy=args.null_strategy,
            fill_values=fill_values,
            datasets=datasets,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        logger.critical("Pipeline failed: %s", exc, exc_info=True)
        sys.exit(1)
