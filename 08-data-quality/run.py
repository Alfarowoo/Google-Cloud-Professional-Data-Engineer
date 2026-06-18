#!/usr/bin/env python3
"""CLI entry point for the Data Quality Framework.

Usage:
    python run.py --dataset path/to/data
    python run.py --dataset path/to/data --rules rules/custom_rules.yaml
    python run.py --report --format html
    python run.py --dataset path/to/data --alerts alerts.json --severity CRITICAL
"""

from __future__ import annotations

import argparse
import logging
import sys

# Ensure the project root is on sys.path so that ``framework`` is importable.
if __name__ == "__main__" and __package__ is None:
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))

from framework.run_checks import run_quality_checks


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Data Quality Framework — run quality checks on datasets",
    )
    parser.add_argument(
        "--dataset",
        default=None,
        help="Path to a data file (Parquet / CSV) or directory",
    )
    parser.add_argument(
        "--rules",
        default=None,
        help="Path to a YAML file with custom business rules",
    )
    parser.add_argument(
        "--output-dir",
        default="reports",
        help="Directory to write generated reports into (default: reports/)",
    )
    parser.add_argument(
        "--alerts",
        default=None,
        help="Path for JSON alert log (optional)",
    )
    parser.add_argument(
        "--severity",
        default="WARNING",
        choices=["CRITICAL", "WARNING", "SUGGESTION"],
        help="Minimum severity for alerts (default: WARNING)",
    )
    parser.add_argument(
        "--format",
        nargs="+",
        default=["json", "html", "md"],
        choices=["json", "html", "md"],
        help="Report format(s) to generate (default: all)",
    )
    parser.add_argument(
        "--report-only",
        dest="report_only",
        default=None,
        help="Re-generate reports from an existing JSON report file (not yet implemented)",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable debug logging",
    )
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s [%(name)s] %(message)s",
    )

    if not args.dataset:
        parser.print_help()
        sys.exit(1)

    result = run_quality_checks(
        dataset_path=args.dataset,
        rules_yaml=args.rules,
        output_dir=args.output_dir,
        alerts_file=args.alerts,
        severity=args.severity,
        formats=args.format,
    )

    if "error" in result:
        print(f"ERROR: {result['error']}", file=sys.stderr)
        sys.exit(1)

    report = result["report"]
    metrics = result["metrics"]
    paths = result["report_paths"]
    alerts = result["alerts"]

    print("\n" + "=" * 60)
    print("  DATA QUALITY RUN COMPLETE")
    print("=" * 60)
    print(f"  Dataset:     {report.dataset}")
    print(f"  Checks:      {report.passed_checks}/{report.total_checks} passed")
    print(f"  Pass rate:   {report.pass_rate:.1%}")
    print(f"  Duration:    {report.duration_seconds():.1f}s")
    print(f"  Overall DQ:  {metrics.overall:.1%}")
    print(f"  Trend:       {metrics.trend_direction()}")
    print()
    print("  Reports generated:")
    for fmt, p in paths.items():
        print(f"    {fmt.upper():>4}: {p}")
    if alerts:
        print(f"\n  Alerts triggered: {len(alerts)}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
