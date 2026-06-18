#!/usr/bin/env python3
"""
Test Orchestrator
=================
Discovers and runs pytest for each project directory, aggregates coverage
reports, tracks test durations, and produces a failure summary.

Usage:
    python scripts/run_all_tests.py
    python scripts/run_all_tests.py --skip security-scan
    python scripts/run_all_tests.py --parallel
    python scripts/run_all_tests.py --output report.json

Exit codes:
    0 — All tests passed
    1 — Some tests failed
"""

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ── Constants ────────────────────────────────────────────────────────────────

PROJECTS_TO_TEST: List[str] = [
    "01-data-lake",
    "02-etl",
    "03-data-warehouse",
    "04-stream-processing",
    "05-batch-processing",
    "06-orchestration",
    "07-ml-pipeline",
    "08-stream-processing",
]

EXCLUDED_DIRS: List[str] = [
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".git",
    ".tox",
    ".pytest_cache",
]

DEFAULT_TIMEOUT: int = 300  # seconds per project


# ── Data structures ──────────────────────────────────────────────────────────

@dataclass
class TestResult:
    """Result of running tests in a single project."""

    project: str
    passed: bool
    duration_sec: float
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    test_count: int = 0
    failure_count: int = 0
    error_count: int = 0
    coverage_percent: Optional[float] = None


@dataclass
class AggregateReport:
    """Aggregate results across all tested projects."""

    total_projects: int = 0
    passed_projects: int = 0
    failed_projects: int = 0
    total_duration_sec: float = 0.0
    total_tests: int = 0
    total_failures: int = 0
    total_errors: int = 0
    coverage_percent: Optional[float] = None
    results: List[TestResult] = field(default_factory=list)
    failures: List[Tuple[str, str]] = field(default_factory=list)

    def add_result(self, result: TestResult) -> None:
        self.results.append(result)
        self.total_projects += 1
        self.total_duration_sec += result.duration_sec
        self.total_tests += result.test_count
        self.total_failures += result.failure_count
        self.total_errors += result.error_count

        if result.passed:
            self.passed_projects += 1
        else:
            self.failed_projects += 1
            self.failures.append((result.project, f"{result.failure_count} failures, {result.error_count} errors"))

    @property
    def overall_passed(self) -> bool:
        return self.failed_projects == 0 and self.total_failures == 0 and self.total_errors == 0


# ── Project discovery ────────────────────────────────────────────────────────

def find_project_root() -> Path:
    """Walk up from CWD or script location to find repo root."""
    for candidate in [Path.cwd(), Path(__file__).resolve().parent.parent]:
        if (candidate / ".github").exists():
            return candidate
    return Path.cwd()


def discover_testable_projects(project_root: Path) -> List[Path]:
    """Discover projects that have a tests/ directory."""
    projects: List[Path] = []
    for name in PROJECTS_TO_TEST:
        proj_dir = project_root / name
        if proj_dir.is_dir() and (proj_dir / "tests").is_dir():
            projects.append(proj_dir)
    return projects


# ── Test execution ───────────────────────────────────────────────────────────

def run_tests_for_project(
    project_dir: Path,
    timeout: int = DEFAULT_TIMEOUT,
    extra_args: Optional[List[str]] = None,
) -> TestResult:
    """Run pytest for a single project directory and return results."""
    project_name = project_dir.name
    start = time.time()

    cmd = [
        sys.executable, "-m", "pytest",
        "tests/",
        "-v",
        "--junitxml", f"test-results-{project_name}.xml",
    ]
    if extra_args:
        cmd.extend(extra_args)

    # Add coverage if pytest-cov is available
    cov_cmd = cmd + [
        "--cov", str(project_dir),
        "--cov-report", "term",
    ]

    print(f"\n{'=' * 60}")
    print(f"  Running tests: {project_name}")
    print(f"  Command: {' '.join(cov_cmd)}")
    print(f"{'=' * 60}")

    try:
        proc = subprocess.run(
            cov_cmd,
            cwd=project_dir,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return TestResult(
            project=project_name,
            passed=False,
            duration_sec=time.time() - start,
            exit_code=-1,
            stdout="",
            stderr=f"Timed out after {timeout}s",
        )

    duration = time.time() - start

    # Parse test counts from pytest output (approximate)
    stdout = proc.stdout
    stderr = proc.stderr
    test_count = 0
    failure_count = 0
    error_count = 0

    for line in stdout.splitlines():
        if "passed" in line and "failed" in line and "error" in line:
            # e.g. "3 passed, 1 failed, 2 errors in 5.12s"
            parts = line.strip().split()
            for i, part in enumerate(parts):
                if part == "passed" and i > 0:
                    try:
                        test_count += int(parts[i - 1].strip())
                    except ValueError:
                        pass
                elif part == "failed" and i > 0:
                    try:
                        failure_count += int(parts[i - 1].strip())
                    except ValueError:
                        pass
                elif part == "errors" and i > 0:
                    try:
                        error_count += int(parts[i - 1].strip())
                    except ValueError:
                        pass

    # Parse coverage from output
    coverage_percent: Optional[float] = None
    for line in stdout.splitlines():
        if "TOTAL" in line and "%" in line:
            # e.g. "TOTAL    150    42     72%"
            parts = line.strip().split()
            if len(parts) >= 3:
                try:
                    coverage_str = parts[-1].rstrip("%")
                    coverage_percent = float(coverage_str)
                except ValueError:
                    pass

    passed = proc.returncode == 0

    if passed:
        print(f"  ✅ {project_name}: All tests passed ({duration:.1f}s)")
    else:
        print(f"  ❌ {project_name}: Tests failed (exit={proc.returncode}, {duration:.1f}s)")
        # Print last few lines of stderr for context
        err_lines = stderr.strip().splitlines()
        if err_lines:
            for line in err_lines[-10:]:
                print(f"     {line}")

    return TestResult(
        project=project_name,
        passed=passed,
        duration_sec=duration,
        exit_code=proc.returncode,
        stdout=stdout,
        stderr=stderr,
        test_count=test_count or extract_test_count(stdout),
        failure_count=failure_count,
        error_count=error_count,
        coverage_percent=coverage_percent,
    )


def extract_test_count(stdout: str) -> int:
    """Fallback: count 'PASSED' or 'PASS' test lines when pytest parsing fails."""
    count = 0
    for line in stdout.splitlines():
        if "PASSED" in line or "PASS" in line:
            count += 1
    return count


# ── Reporting ────────────────────────────────────────────────────────────────

def print_report(report: AggregateReport) -> None:
    """Print formatted aggregate report to stdout."""
    print("\n" + "=" * 60)
    print("  AGGREGATE TEST REPORT")
    print("=" * 60)
    print(f"  Projects:        {report.total_projects}")
    print(f"  ✅ Passed:       {report.passed_projects}")
    print(f"  ❌ Failed:       {report.failed_projects}")
    print(f"  Total tests:     {report.total_tests}")
    print(f"  Total failures:  {report.total_failures}")
    print(f"  Total errors:    {report.total_errors}")
    print(f"  Total duration:  {report.total_duration_sec:.1f}s")
    if report.coverage_percent is not None:
        print(f"  Coverage:        {report.coverage_percent:.1f}%")
    print("=" * 60)

    if report.failures:
        print("\n  Failure Summary:")
        for project, reason in report.failures:
            print(f"    ❌ {project}: {reason}")

    print(f"\n  Overall: {'✅ ALL PASSED' if report.overall_passed else '❌ SOME FAILED'}")

    if report.results:
        print(f"\n  {'Project':<25} {'Status':<10} {'Duration':<10} {'Tests':<8} {'Coverage':<10}")
        print(f"  {'-'*25} {'-'*10} {'-'*10} {'-'*8} {'-'*10}")
        for r in report.results:
            status = "✅" if r.passed else "❌"
            cov = f"{r.coverage_percent:.1f}%" if r.coverage_percent else "N/A"
            print(f"  {r.project:<25} {status:<10} {r.duration_sec:<10.1f} {r.test_count:<8} {cov:<10}")


def export_report(report: AggregateReport, output_path: Path) -> None:
    """Export report as JSON."""
    data: Dict[str, Any] = {
        "overall_passed": report.overall_passed,
        "total_projects": report.total_projects,
        "passed_projects": report.passed_projects,
        "failed_projects": report.failed_projects,
        "total_tests": report.total_tests,
        "total_failures": report.total_failures,
        "total_errors": report.total_errors,
        "total_duration_sec": report.total_duration_sec,
        "coverage_percent": report.coverage_percent,
        "results": [
            {
                "project": r.project,
                "passed": r.passed,
                "duration_sec": r.duration_sec,
                "exit_code": r.exit_code,
                "test_count": r.test_count,
                "failure_count": r.failure_count,
                "error_count": r.error_count,
                "coverage_percent": r.coverage_percent,
            }
            for r in report.results
        ],
        "failures": [
            {"project": p, "reason": r} for p, r in report.failures
        ],
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    print(f"\n📄 Report exported to: {output_path}")


# ── CLI ──────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run all project tests and produce an aggregate report."
    )
    parser.add_argument(
        "--skip",
        type=str,
        nargs="*",
        default=[],
        help="Project names to skip (e.g., --skip 07-ml-pipeline)",
    )
    parser.add_argument(
        "--parallel",
        action="store_true",
        help="Run tests in parallel using ThreadPoolExecutor",
    )
    parser.add_argument(
        "--output",
        type=str,
        help="Export report as JSON to this path",
    )
    parser.add_argument(
        "--max-workers",
        type=int,
        default=4,
        help="Maximum parallel workers (default: 4)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"Per-project timeout in seconds (default: {DEFAULT_TIMEOUT})",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Print detailed stdout/stderr for failures",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    project_root = find_project_root()
    projects = discover_testable_projects(project_root)

    # Filter skipped projects
    skip_set = set(args.skip)
    projects = [p for p in projects if p.name not in skip_set]

    if not projects:
        print("❌ No testable projects found with a tests/ directory.")
        return 1

    print(f"📁 Project root: {project_root}")
    print(f"🔍 Found {len(projects)} testable project(s): {[p.name for p in projects]}")
    if skip_set:
        print(f"⏭️  Skipping: {skip_set}")

    report = AggregateReport()

    if args.parallel:
        print(f"\n🚀 Running tests in parallel ({args.max_workers} workers)...")
        with ThreadPoolExecutor(max_workers=args.max_workers) as executor:
            future_map = {
                executor.submit(run_tests_for_project, p, args.timeout): p
                for p in projects
            }
            for future in as_completed(future_map):
                result = future.result()
                report.add_result(result)
    else:
        for project_dir in projects:
            result = run_tests_for_project(project_dir, args.timeout)
            report.add_result(result)

    # Compute aggregate coverage
    non_null_cov = [r.coverage_percent for r in report.results if r.coverage_percent is not None]
    if non_null_cov:
        report.coverage_percent = sum(non_null_cov) / len(non_null_cov)

    print_report(report)

    if args.output:
        export_report(report, Path(args.output))

    return 0 if report.overall_passed else 1


if __name__ == "__main__":
    sys.exit(main())
