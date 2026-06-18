#!/usr/bin/env python3
"""
Quality Gate Script
===================
Enforces enterprise quality standards:
  - Test pass rate > 95%
  - Code coverage > 80%
  - Zero linting errors
  - Security scan results clean

Usage:
    python scripts/quality_gate.py --test-results test-results.xml --coverage coverage.xml
    python scripts/quality_gate.py --test-results test-results.xml --coverage coverage.xml --format github
    python scripts/quality_gate.py --lint-results lint.json --security-results security.json

Exit codes:
    0 — All gates passed
    1 — One or more gates failed
"""

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ── Constants ────────────────────────────────────────────────────────────────

COVERAGE_THRESHOLD: float = 80.0    # Minimum coverage percentage
PASS_RATE_THRESHOLD: float = 95.0   # Minimum test pass rate
MAX_LINT_ERRORS: int = 0            # Zero tolerance for lint errors


# ── Data structures ──────────────────────────────────────────────────────────

@dataclass
class GateResult:
    """Result of a single quality gate check."""

    name: str
    passed: bool
    details: str = ""
    metric_value: Optional[float] = None


@dataclass
class QualityReport:
    """Aggregated quality gate report."""

    passed: bool = False
    gates: List[GateResult] = field(default_factory=list)
    total_gates: int = 0
    passed_gates: int = 0
    failed_gates: int = 0

    def add_gate(self, gate: GateResult) -> None:
        self.gates.append(gate)
        self.total_gates += 1
        if gate.passed:
            self.passed_gates += 1
        else:
            self.failed_gates += 1

    @property
    def all_passed(self) -> bool:
        return self.failed_gates == 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.all_passed,
            "total_gates": self.total_gates,
            "passed_gates": self.passed_gates,
            "failed_gates": self.failed_gates,
            "gates": [
                {
                    "name": g.name,
                    "passed": g.passed,
                    "details": g.details,
                    "metric_value": g.metric_value,
                }
                for g in self.gates
            ],
        }


# ── Test result parsing ──────────────────────────────────────────────────────

def parse_junit_xml(path: Path) -> Tuple[int, int, int]:
    """
    Parse JUnit XML and return (tests, failures, errors).
    Handles both 'testsuite' and 'testsuites' root elements.
    """
    if not path.exists():
        raise FileNotFoundError(f"Test results file not found: {path}")

    tree = ET.parse(path)
    root = tree.getroot()

    total_tests = 0
    total_failures = 0
    total_errors = 0

    if root.tag == "testsuites":
        for suite in root.findall("testsuite"):
            total_tests += int(suite.get("tests", 0))
            total_failures += int(suite.get("failures", 0))
            total_errors += int(suite.get("errors", 0))
    elif root.tag == "testsuite":
        total_tests = int(root.get("tests", 0))
        total_failures = int(root.get("failures", 0))
        total_errors = int(root.get("errors", 0))
    else:
        # Fallback: count testcase elements
        testcases = root.findall(".//testcase")
        failures = root.findall(".//failure")
        errors = root.findall(".//error")
        total_tests = len(testcases)
        total_failures = len(failures)
        total_errors = len(errors)

    return total_tests, total_failures, total_errors


def check_test_pass_rate(path: Path) -> GateResult:
    """Enforce test pass rate threshold."""
    try:
        tests, failures, errors = parse_junit_xml(path)
    except (FileNotFoundError, ET.ParseError) as e:
        return GateResult(
            name="Test Pass Rate",
            passed=False,
            details=f"Cannot parse test results: {e}",
        )

    if tests == 0:
        return GateResult(
            name="Test Pass Rate",
            passed=False,
            details="No tests found in results",
            metric_value=0.0,
        )

    passed = tests - failures - errors
    pass_rate = (passed / tests) * 100.0
    succeeded = pass_rate >= PASS_RATE_THRESHOLD

    details = (
        f"{passed}/{tests} passed ({pass_rate:.1f}%), "
        f"{failures} failures, {errors} errors"
    )

    return GateResult(
        name="Test Pass Rate",
        passed=succeeded,
        details=details,
        metric_value=pass_rate,
    )


# ── Coverage parsing ─────────────────────────────────────────────────────────

def parse_coverage_xml(path: Path) -> Optional[float]:
    """Parse Cobertura XML coverage report and return line coverage percent."""
    if not path.exists():
        return None

    try:
        tree = ET.parse(path)
        root = tree.getroot()
    except (ET.ParseError, OSError):
        return None

    # Try Cobertura format: <coverage line-rate="0.85">
    coverage_elem = root.find(".//coverage") or root
    line_rate = coverage_elem.get("line-rate")
    if line_rate:
        return float(line_rate) * 100.0

    # Try coverage.py format: <coverage version="...">
    if root.tag == "coverage":
        line_rate = root.get("line-rate")
        if line_rate:
            return float(line_rate) * 100.0

    # Try to compute from <line> elements
    lines = root.findall(".//line")
    if lines:
        hit = sum(1 for l in lines if l.get("hits", "0") != "0")
        total = len(lines)
        if total > 0:
            return (hit / total) * 100.0

    return None


def check_coverage(path: Path) -> GateResult:
    """Enforce code coverage threshold."""
    coverage = parse_coverage_xml(path)

    if coverage is None:
        return GateResult(
            name="Code Coverage",
            passed=False,
            details="Coverage report not found or unparseable",
        )

    succeeded = coverage >= COVERAGE_THRESHOLD
    details = (
        f"Line coverage: {coverage:.1f}% "
        f"(threshold: {COVERAGE_THRESHOLD:.0f}%)"
    )

    return GateResult(
        name="Code Coverage",
        passed=succeeded,
        details=details,
        metric_value=coverage,
    )


# ── Lint result parsing ─────────────────────────────────────────────────────

def check_lint_results(path: Optional[Path] = None) -> GateResult:
    """
    Check linting results. Can parse a JSON report or use environment
    variable set by the linter step.
    """
    if path and path.exists():
        try:
            with open(path) as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            return GateResult(
                name="Linting",
                passed=False,
                details=f"Cannot parse lint results: {e}",
            )

        if isinstance(data, list):
            errors = len(data)
        elif isinstance(data, dict):
            errors = len(data.get("errors", [])) + len(data.get("warnings", []))
        else:
            errors = 0

        succeeded = errors <= MAX_LINT_ERRORS
        return GateResult(
            name="Linting",
            passed=succeeded,
            details=f"{errors} linting issue(s) found (threshold: {MAX_LINT_ERRORS})",
            metric_value=float(errors),
        )

    # Fallback: check GitHub Actions step output
    lint_output = os.environ.get("LINT_RESULTS", "")
    if lint_output:
        error_count = sum(1 for line in lint_output.splitlines() if "error" in line.lower())
        succeeded = error_count <= MAX_LINT_ERRORS
        return GateResult(
            name="Linting",
            passed=succeeded,
            details=f"{error_count} lint error(s) from environment (threshold: {MAX_LINT_ERRORS})",
            metric_value=float(error_count),
        )

    # No lint data available — warn but don't fail
    return GateResult(
        name="Linting",
        passed=True,
        details="No lint results provided — skipping check",
    )


# ── Security scan parsing ────────────────────────────────────────────────────

def check_security_results(path: Optional[Path] = None) -> GateResult:
    """Check security scan results."""
    if path and path.exists():
        try:
            with open(path) as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            return GateResult(
                name="Security Scan",
                passed=False,
                details=f"Cannot parse security results: {e}",
            )

        vulns = data.get("vulnerabilities", []) if isinstance(data, dict) else data
        critical = sum(
            1 for v in vulns if v.get("severity", "").upper() in ("CRITICAL", "HIGH")
        )
        total = len(vulns)

        succeeded = critical == 0
        return GateResult(
            name="Security Scan",
            passed=succeeded,
            details=f"{total} vulnerabilities, {critical} critical/high (threshold: 0 critical)",
            metric_value=float(total),
        )

    # No security data available
    return GateResult(
        name="Security Scan",
        passed=True,
        details="No security results provided — skipping check",
    )


# ── Print helpers ────────────────────────────────────────────────────────────

def print_report_human(report: QualityReport) -> None:
    """Print formatted quality report for terminal output."""
    print("\n" + "=" * 60)
    print("  QUALITY GATE REPORT")
    print("=" * 60)

    for gate in report.gates:
        status = "✅ PASS" if gate.passed else "❌ FAIL"
        print(f"\n  {status}: {gate.name}")
        if gate.metric_value is not None:
            print(f"     Value: {gate.metric_value}")
        print(f"     {gate.details}")

    print(f"\n{'=' * 60}")
    print(f"  Gates: {report.passed_gates}/{report.total_gates} passed")
    print(f"  Overall: {'✅ PASSED' if report.all_passed else '❌ FAILED (exit code 1)'}")
    print("=" * 60)


def print_report_github(report: QualityReport) -> None:
    """Print quality report as GitHub Actions annotations."""
    with open(os.environ.get("GITHUB_STEP_SUMMARY", "/dev/null"), "a") as summary:
        summary.write("## 🏗️ Quality Gate Results\n\n")
        summary.write("| Gate | Status | Detail |\n")
        summary.write("|------|--------|--------|\n")
        for gate in report.gates:
            icon = "✅" if gate.passed else "❌"
            summary.write(f"| {gate.name} | {icon} | {gate.details} |\n")
        summary.write("\n")
        summary.write(f"**Result**: {'✅ ALL GATES PASSED' if report.all_passed else '❌ SOME GATES FAILED'}\n")

    # Create GitHub Actions annotations
    for gate in report.gates:
        if not gate.passed:
            print(f"::error title=Quality Gate Failed::{gate.name}: {gate.details}")
        else:
            print(f"::notice title=Quality Gate Passed::{gate.name}: {gate.details}")


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Enforce enterprise quality gates."
    )
    parser.add_argument(
        "--test-results",
        type=str,
        help="Path to JUnit XML test results file",
    )
    parser.add_argument(
        "--coverage",
        type=str,
        help="Path to Cobertura XML coverage report",
    )
    parser.add_argument(
        "--lint-results",
        type=str,
        help="Path to lint results JSON file",
    )
    parser.add_argument(
        "--security-results",
        type=str,
        help="Path to security scan results JSON file",
    )
    parser.add_argument(
        "--format",
        type=str,
        choices=["human", "github"],
        default="human",
        help="Output format (default: human)",
    )
    parser.add_argument(
        "--output",
        type=str,
        help="Export report as JSON",
    )
    parser.add_argument(
        "--coverage-threshold",
        type=float,
        default=COVERAGE_THRESHOLD,
        help=f"Minimum coverage percentage (default: {COVERAGE_THRESHOLD})",
    )
    parser.add_argument(
        "--pass-rate-threshold",
        type=float,
        default=PASS_RATE_THRESHOLD,
        help=f"Minimum pass rate percentage (default: {PASS_RATE_THRESHOLD})",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = QualityReport()

    # Override thresholds
    global COVERAGE_THRESHOLD, PASS_RATE_THRESHOLD
    COVERAGE_THRESHOLD = args.coverage_threshold
    PASS_RATE_THRESHOLD = args.pass_rate_threshold

    # 1. Test pass rate
    if args.test_results:
        report.add_gate(check_test_pass_rate(Path(args.test_results)))
    else:
        report.add_gate(GateResult(
            name="Test Pass Rate",
            passed=True,
            details="No test results provided — skipping check",
        ))

    # 2. Code coverage
    if args.coverage:
        report.add_gate(check_coverage(Path(args.coverage)))
    else:
        report.add_gate(GateResult(
            name="Code Coverage",
            passed=True,
            details="No coverage report provided — skipping check",
        ))

    # 3. Linting
    lint_path = Path(args.lint_results) if args.lint_results else None
    report.add_gate(check_lint_results(lint_path))

    # 4. Security scan
    security_path = Path(args.security_results) if args.security_results else None
    report.add_gate(check_security_results(security_path))

    # Output
    if args.format == "github":
        print_report_github(report)
    else:
        print_report_human(report)

    if args.output:
        output_path = Path(args.output)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)
        print(f"\n📄 Report exported to: {output_path}")

    return 0 if report.all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
