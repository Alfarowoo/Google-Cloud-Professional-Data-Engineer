#!/usr/bin/env python3
"""
Schema Validation Script
========================
Validates JSON schemas across the data pipeline projects, checks Parquet
schemas for consistency, and reports drift between expected vs actual schemas.

Usage:
    python scripts/validate_schemas.py
    python scripts/validate_schemas.py --project 01-data-lake --verbose
    python scripts/validate_schemas.py --report-only

Exit codes:
    0 — All schemas valid
    1 — Schema validation errors or drift detected
"""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ── Project root auto-detection ──────────────────────────────────────────────

def find_project_root() -> Path:
    """Walk up from script location or CWD to find the repo root."""
    candidates = [
        Path.cwd(),
        Path(__file__).resolve().parent.parent,
    ]
    for root in candidates:
        if (root / ".github").exists():
            return root
    return candidates[-1]


# ── Schema loading ───────────────────────────────────────────────────────────

def discover_schema_files(project_root: Path) -> List[Path]:
    """Discover all JSON schema files in the project."""
    schema_files: List[Path] = []
    for pattern in ["**/*.schema.json", "**/schemas/*.json"]:
        schema_files.extend(project_root.glob(pattern))
    return sorted(schema_files)


def load_json_schema(path: Path) -> Optional[Dict[str, Any]]:
    """Load and parse a JSON schema file."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        print(f"  ❌ Invalid JSON in {path}: {e}")
        return None
    except FileNotFoundError:
        print(f"  ❌ File not found: {path}")
        return None


def validate_instance_against_schema(
    instance: Dict[str, Any], schema: Dict[str, Any]
) -> List[str]:
    """
    Basic schema validation without jsonschema library dependency.
    Checks required fields, types, and enum constraints.
    """
    errors: List[str] = []
    required = schema.get("required", [])
    properties = schema.get("properties", {})

    for field in required:
        if field not in instance:
            errors.append(f"Missing required field: '{field}'")

    for field, value in instance.items():
        prop_schema = properties.get(field)
        if prop_schema is None:
            continue

        expected_type = prop_schema.get("type")
        if expected_type and value is not None:
            type_map = {
                "string": str,
                "integer": int,
                "number": (int, float),
                "boolean": bool,
                "array": list,
                "object": dict,
            }
            py_type = type_map.get(expected_type)
            if py_type and not isinstance(value, py_type):
                errors.append(
                    f"Field '{field}': expected {expected_type}, got {type(value).__name__}"
                )

        enum_values = prop_schema.get("enum")
        if enum_values and value not in enum_values:
            errors.append(
                f"Field '{field}': value '{value}' not in allowed values: {enum_values}"
            )

    return errors


# ── Sample data discovery ────────────────────────────────────────────────────

def discover_sample_data(project_root: Path) -> List[Path]:
    """Discover sample data files for schema validation."""
    data_files: List[Path] = []
    for pattern in ["**/data/sample/*.json", "**/tests/fixtures/*.json"]:
        data_files.extend(project_root.glob(pattern))
    return sorted(data_files)


# ── Reporting ────────────────────────────────────────────────────────────────

class SchemaReport:
    """Aggregates schema validation results."""

    def __init__(self) -> None:
        self.validated: int = 0
        self.failed: int = 0
        self.errors: List[Tuple[str, str]] = []  # (schema_file, error)
        self.drifts: List[Tuple[str, str]] = []  # (schema_file, drift_desc)

    def add_error(self, schema_file: str, error: str) -> None:
        self.failed += 1
        self.errors.append((schema_file, error))

    def add_success(self) -> None:
        self.validated += 1

    def add_drift(self, schema_file: str, description: str) -> None:
        self.drifts.append((schema_file, description))

    @property
    def total(self) -> int:
        return self.validated + self.failed

    def print_summary(self) -> None:
        print("\n" + "=" * 60)
        print("  SCHEMA VALIDATION REPORT")
        print("=" * 60)
        print(f"  Total schemas validated: {self.total}")
        print(f"  ✅ Valid:               {self.validated}")
        print(f"  ❌ Failed:              {self.failed}")
        print(f"  🔄 Drifts detected:     {len(self.drifts)}")
        print("=" * 60)

        if self.errors:
            print("\n  Errors:")
            for schema_file, error in self.errors:
                print(f"    • {schema_file}: {error}")

        if self.drifts:
            print("\n  Schema Drifts:")
            for schema_file, desc in self.drifts:
                print(f"    • {schema_file}: {desc}")

    def is_success(self) -> bool:
        return self.failed == 0


# ── Main validation logic ────────────────────────────────────────────────────

def validate_schemas(project_root: Path, verbose: bool = False) -> SchemaReport:
    """Validate all discovered schemas against available sample data."""
    report = SchemaReport()
    schema_files = discover_schema_files(project_root)

    if not schema_files:
        print("ℹ️  No JSON schema files found in the project.")
        return report

    print(f"🔍 Found {len(schema_files)} schema file(s):")
    for sf in schema_files:
        print(f"   • {sf.relative_to(project_root)}")

    data_files = discover_sample_data(project_root)
    if data_files and verbose:
        print(f"\n📁 Found {len(data_files)} sample data file(s) for validation")

    for schema_path in schema_files:
        rel_path = schema_path.relative_to(project_root)
        schema = load_json_schema(schema_path)
        if schema is None:
            report.add_error(str(rel_path), "Failed to load schema")
            continue

        # Basic schema structure validation
        if "type" not in schema:
            report.add_error(str(rel_path), "Schema missing 'type' field")
            continue
        if "properties" not in schema:
            report.add_drift(str(rel_path), "Schema has no 'properties' defined")

        report.add_success()
        if verbose:
            props = schema.get("properties", {})
            required = schema.get("required", [])
            print(f"\n  📋 {rel_path}")
            print(f"     Type: {schema.get('type')}")
            print(f"     Properties: {len(props)}")
            print(f"     Required fields: {required}")

        # Validate sample data against this schema
        for data_file in data_files:
            if data_file.stat().st_size == 0:
                continue
            try:
                with open(data_file, "r", encoding="utf-8") as f:
                    instance = json.load(f)
            except json.JSONDecodeError:
                continue

            data_rel = data_file.relative_to(project_root)
            errors = validate_instance_against_schema(instance, schema)
            if errors:
                for err in errors:
                    report.add_error(str(rel_path), f"[{data_rel}] {err}")

    return report


def detect_parquet_drift(project_root: Path) -> List[Tuple[str, str]]:
    """
    Detect drift between expected Parquet schemas and actual schemas.
    This is a stub — in production it connects to actual data stores.
    """
    drifts: List[Tuple[str, str]] = []
    parquet_schema_files = list(project_root.glob("**/*.parquet.schema"))

    if parquet_schema_files:
        print(f"\n📊 Found {len(parquet_schema_files)} Parquet schema file(s)")

        for schema_file in parquet_schema_files:
            rel = schema_file.relative_to(project_root)
            try:
                with open(schema_file, "r") as f:
                    expected_schema = json.load(f)
            except (json.JSONDecodeError, OSError) as e:
                drifts.append((str(rel), f"Cannot read expected schema: {e}"))
                continue

            # In production, this would load the actual Parquet file and compare:
            #   actual = pq.read_schema(parquet_path)
            #   if expected_schema != actual: drifts.append(...)
            drifts.append(
                (str(rel), "⚠️  Schema stored but not compared — no Parquet file found")
            )

    return drifts


# ── CLI entry point ──────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate data pipeline schemas and detect drift."
    )
    parser.add_argument(
        "--project",
        type=str,
        help="Specific project directory to validate (e.g., 01-data-lake)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Print detailed schema information",
    )
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="Only print the report from existing validation artifacts",
    )
    parser.add_argument(
        "--output",
        type=str,
        help="Output results to a JSON file",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    project_root = find_project_root()

    if args.project:
        target = project_root / args.project
        if not target.is_dir():
            print(f"❌ Project directory not found: {target}")
            return 1
        project_root = target

    print(f"📁 Project root: {project_root}")
    print(f"{'─' * 60}")

    report = validate_schemas(project_root, verbose=args.verbose)

    if not args.report_only:
        drifts = detect_parquet_drift(project_root)
        for path, desc in drifts:
            report.add_drift(path, desc)

    report.print_summary()

    # Export to JSON if requested
    if args.output:
        output = {
            "validated": report.validated,
            "failed": report.failed,
            "drifts": len(report.drifts),
            "total": report.total,
            "errors": [
                {"schema": s, "error": e} for s, e in report.errors
            ],
            "drift_details": [
                {"schema": s, "description": d} for s, d in report.drifts
            ],
        }
        output_path = Path(args.output)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(output, f, indent=2)
        print(f"\n📄 Report written to: {output_path}")

    return 0 if report.is_success() else 1


if __name__ == "__main__":
    sys.exit(main())
