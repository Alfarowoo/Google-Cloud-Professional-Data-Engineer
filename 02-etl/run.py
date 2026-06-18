#!/usr/bin/env python3
"""CLI entry point for the Enterprise ETL Pipeline.

Usage::

    # Run all sources
    python run.py

    # Run specific sources
    python run.py --sources csv,json
    python run.py --sources api --api-url http://localhost:8000

    # Validate only (skip transform & load)
    python run.py --sources csv --validate-only

    # Dry run (extract and validate, no load)
    python run.py --dry-run
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

import click

# Add the project root to sys.path so imports work
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@click.command()
@click.option(
    "--sources",
    default="csv,json,api",
    show_default=True,
    help="Comma-separated list of sources to process (csv, json, api).",
)
@click.option(
    "--config",
    default="config/pipeline_config.yaml",
    show_default=True,
    help="Path to pipeline configuration YAML.",
)
@click.option(
    "--api-url",
    default=None,
    help="Override the API base URL (e.g. http://localhost:8000).",
)
@click.option(
    "--validate-only",
    is_flag=True,
    default=False,
    help="Run Extract + Validate only, skip Transform and Load.",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Print what would be done without actually running.",
)
@click.option(
    "--fail-fast",
    is_flag=True,
    default=False,
    help="Stop pipeline on the first error.",
)
@click.option(
    "--output-dir",
    default=None,
    help="Override the output directory for Parquet files.",
)
@click.option(
    "--log-level",
    default="INFO",
    show_default=True,
    type=click.Choice(["DEBUG", "INFO", "WARNING", "ERROR"]),
    help="Logging level.",
)
@click.option(
    "--sqlite-db",
    default=None,
    help="Override SQLite database path for BigQuery mock.",
)
@click.version_option(version="1.0.0", prog_name="etl-pipeline")
def main(
    sources: str,
    config: str,
    api_url: Optional[str],
    validate_only: bool,
    dry_run: bool,
    fail_fast: bool,
    output_dir: Optional[str],
    log_level: str,
    sqlite_db: Optional[str],
) -> None:
    """Enterprise ETL Pipeline — Extract, Validate, Transform, Load.

    Processes data from CSV files, JSON files, and REST APIs through
    a configurable pipeline with validation, transformation, and loading
    to Parquet files and BigQuery (simulated via SQLite locally).
    """
    source_list = [s.strip().lower() for s in sources.split(",") if s.strip()]

    # Validate source names
    valid_sources = {"csv", "json", "api"}
    for s in source_list:
        if s not in valid_sources:
            click.echo(f"Error: Unknown source '{s}'. Valid options: {', '.join(sorted(valid_sources))}")
            sys.exit(1)

    # Build config overrides
    overrides: dict = {}
    if api_url:
        overrides["api_base_url"] = api_url.rstrip("/")
    if fail_fast:
        overrides["fail_fast"] = True
    if output_dir:
        overrides["output_dir"] = output_dir
    if sqlite_db:
        overrides["sqlite_db_path"] = sqlite_db

    click.echo("=" * 60)
    click.echo("  Enterprise ETL Pipeline v1.0.0")
    click.echo("=" * 60)
    click.echo(f"  Sources:       {', '.join(source_list)}")
    click.echo(f"  Config:        {config}")
    click.echo(f"  Validate only: {validate_only}")
    click.echo(f"  Dry run:       {dry_run}")
    click.echo(f"  Fail fast:     {fail_fast}")
    if api_url:
        click.echo(f"  API URL:       {api_url}")
    click.echo("=" * 60)

    if dry_run:
        click.echo("\n[Dry Run] Pipeline would process the following sources:")
        for s in source_list:
            click.echo(f"  - {s}")
            if s == "csv":
                click.echo(f"    CSV file:     {overrides.get('csv_path', 'sources/data/orders.csv')}")
            elif s == "json":
                click.echo(f"    JSON file:    {overrides.get('json_path', 'sources/data/customers.json')}")
            elif s == "api":
                click.echo(f"    API base URL: {overrides.get('api_base_url', 'http://localhost:8000')}")
        if validate_only:
            click.echo("  (validate-only mode — no transform or load)")
        click.echo("\n[Dry Run] No actions taken.")
        return

    try:
        from pipelines.etl_batch import ETLPipeline

        pipeline = ETLPipeline(config_path=config, overrides=overrides)
        metrics = pipeline.run(sources=source_list, validate_only=validate_only)

        metrics_dict = metrics.to_dict()
        click.echo("\n" + "=" * 60)
        click.echo("  Pipeline Summary")
        click.echo("=" * 60)
        click.echo(f"  Records extracted:  {metrics_dict['records_extracted']}")
        click.echo(f"  Records loaded:     {metrics_dict['records_loaded']}")
        click.echo(f"  Total errors:       {metrics_dict['total_errors']}")
        click.echo(f"  Error rate:         {metrics_dict['error_rate']:.2%}")
        click.echo(f"  Elapsed time:       {metrics_dict['elapsed_seconds']:.2f}s")
        click.echo(f"  DLQ entries:        {metrics_dict['dlq_count']}")
        click.echo("=" * 60)

        if metrics.total_errors > 0:
            click.echo(f"\n⚠  {metrics.total_errors} error(s) occurred. Check DLQ and logs for details.")
            sys.exit(1)

    except Exception as exc:
        click.echo(f"\n❌ Pipeline failed: {exc}", err=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
