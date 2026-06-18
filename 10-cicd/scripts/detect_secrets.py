#!/usr/bin/env python3
"""
Secret Detection Script
=======================
Scans the repository for hardcoded secrets, API keys, passwords, tokens,
and other sensitive data patterns.

Detection capabilities:
  - Generic API keys, passwords, tokens
  - JWT tokens
  - AWS key format (AKIA...)
  - GCP service account keys
  - Private keys (RSA, EC, PGP)
  - .env file scanning
  - Connection strings
  - Slack/webhook URLs

Usage:
    python scripts/detect_secrets.py
    python scripts/detect_secrets.py --path /path/to/repo
    python scripts/detect_secrets.py --verbose
    python scripts/detect_secrets.py --output results.json
    python scripts/detect_secrets.py --exclude "*.md,*.txt"

Exit codes:
    0 — No secrets detected
    1 — Potential secrets found
"""

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Pattern, Set, Tuple


# ── Secret patterns ──────────────────────────────────────────────────────────

# Each pattern is a (name, compiled_regex, severity) tuple
SECRET_PATTERNS: List[Tuple[str, Pattern[str], str]] = [
    # AWS
    ("AWS Access Key ID", re.compile(r"AKIA[0-9A-Z]{16}"), "HIGH"),
    ("AWS Secret Access Key", re.compile(r"(?i)aws(.{0,20})?(secret|access|key).{0,5}[\"']?[A-Za-z0-9\/+=]{40}[\"']?"), "HIGH"),
    ("AWS Session Token", re.compile(r"(?i)(aws-session-token|aws_session_token).{0,5}[\"']?[A-Za-z0-9\/+=]{100,}[\"']?"), "HIGH"),

    # GCP
    ("GCP Service Account Key", re.compile(r"\"private_key_id\":\s*\"[a-f0-9]{32}\""), "CRITICAL"),
    ("GCP API Key", re.compile(r"AIza[0-9A-Za-z\-_]{35}"), "HIGH"),
    ("GCP Client Secret", re.compile(r"(?i)(client_secret|client-secret).{0,5}[\"']?[A-Za-z0-9\-_]{20,}[\"']?"), "HIGH"),

    # Azure
    ("Azure Connection String", re.compile(r"(?i)(DefaultEndpointsProtocol|AccountName|AccountKey|BlobEndpoint|QueueEndpoint|TableEndpoint|FileEndpoint)"), "HIGH"),
    ("Azure Storage Key", re.compile(r"(?i)(AccountKey|account_key).{0,5}[\"']?[A-Za-z0-9\/+=]{40,}[\"']?"), "HIGH"),

    # Generic
    ("Generic API Key", re.compile(r"(?i)(api[_-]?key|api[_-]?secret|apikey).{0,5}[\"']?[0-9a-zA-Z\-_]{16,64}[\"']?"), "HIGH"),
    ("Generic Password", re.compile(r"(?i)(password|passwd|pwd).{0,5}[\"']?[^\s\"']{8,}[\"']?"), "MEDIUM"),
    ("Generic Token", re.compile(r"(?i)(token|bearer|auth).{0,5}[\"']?[A-Za-z0-9\-_.=]{20,100}[\"']?"), "HIGH"),
    ("Secret Key", re.compile(r"(?i)(secret|secret_key|secretkey).{0,5}[\"']?[A-Za-z0-9\-_]{16,64}[\"']?"), "HIGH"),

    # JWT
    ("JWT Token", re.compile(r"eyJ[A-Za-z0-9\-_]+\.eyJ[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+"), "MEDIUM"),

    # Private keys
    ("RSA Private Key", re.compile(r"-----BEGIN RSA PRIVATE KEY-----"), "CRITICAL"),
    ("EC Private Key", re.compile(r"-----BEGIN EC PRIVATE KEY-----"), "CRITICAL"),
    ("PGP Private Key", re.compile(r"-----BEGIN PGP PRIVATE KEY BLOCK-----"), "CRITICAL"),
    ("OpenSSH Private Key", re.compile(r"-----BEGIN OPENSSH PRIVATE KEY-----"), "CRITICAL"),
    ("Generic Private Key", re.compile(r"-----BEGIN PRIVATE KEY-----"), "CRITICAL"),

    # Connection strings
    ("MySQL Connection", re.compile(r"(?i)mysql://[^\s]+@[^\s]+"), "MEDIUM"),
    ("PostgreSQL Connection", re.compile(r"(?i)postgres(ql)?://[^\s]+@[^\s]+"), "MEDIUM"),
    ("MongoDB Connection", re.compile(r"(?i)mongodb://[^\s]+@[^\s]+"), "MEDIUM"),
    ("Redis Connection", re.compile(r"(?i)redis://[^\s]+@[^\s]+"), "MEDIUM"),

    # Webhooks and URLs with credentials
    ("Slack Webhook", re.compile(r"https://hooks\.slack\.com/services/[A-Za-z0-9/]+"), "HIGH"),
    ("GitHub Token", re.compile(r"(?i)(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{36,}"), "CRITICAL"),
    ("GitLab Token", re.compile(r"(?i)(glpat|glptt)-[A-Za-z0-9\-_]{20,}"), "CRITICAL"),
    ("Generic Webhook URL", re.compile(r"https?://[^\s:@]+:[^\s:@]+@[^\s]+"), "HIGH"),

    # Environment files
    (".env Variable Assignment", re.compile(r"^[A-Z][A-Z0-9_]+=[^\s#]{10,}"), "MEDIUM"),

    # Hash-based secrets
    ("MD5/Crypt Hash-like", re.compile(r"\$1\$.{8}\$.{22}"), "LOW"),
    ("SHA-512 Crypt Hash-like", re.compile(r"\$6\$.{8}\$.{86}"), "LOW"),
    ("bcrypt Hash", re.compile(r"\$2[aby]\$.{56}"), "LOW"),
]

# Directories and file patterns to always exclude
EXCLUDE_DIRS: Set[str] = {
    ".git", "node_modules", ".venv", "venv", "__pycache__",
    ".tox", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    "dist", "build", "*.egg-info", ".terraform",
}

EXCLUDE_FILE_PATTERNS: List[Pattern[str]] = [
    re.compile(r"\.(png|jpg|jpeg|gif|bmp|ico|svg|woff|woff2|eot|ttf|otf|pyc|pyo|so|dll|exe|bin)$"),
    re.compile(r"(package-lock|yarn\.lock|poetry\.lock|Cargo\.lock)\.json$"),
    re.compile(r"\.gitkeep$"),
]


# ── Data structures ──────────────────────────────────────────────────────────

@dataclass
class Finding:
    """A single secret detection finding."""

    file: str
    line: int
    pattern: str
    severity: str
    snippet: str
    column: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file": self.file,
            "line": self.line,
            "column": self.column,
            "pattern": self.pattern,
            "severity": self.severity,
            "snippet": self.snippet[:120],  # Truncate for safety
        }


@dataclass
class ScanReport:
    """Aggregated scan results."""

    findings: List[Finding] = field(default_factory=list)
    files_scanned: int = 0
    files_skipped: int = 0

    def add_finding(self, finding: Finding) -> None:
        self.findings.append(finding)

    @property
    def critical_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "CRITICAL")

    @property
    def high_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "HIGH")

    @property
    def medium_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "MEDIUM")

    @property
    def low_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "LOW")

    @property
    def has_secrets(self) -> bool:
        return len(self.findings) > 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "has_secrets": self.has_secrets,
            "total_findings": len(self.findings),
            "by_severity": {
                "CRITICAL": self.critical_count,
                "HIGH": self.high_count,
                "MEDIUM": self.medium_count,
                "LOW": self.low_count,
            },
            "files_scanned": self.files_scanned,
            "files_skipped": self.files_skipped,
            "findings": [f.to_dict() for f in self.findings],
        }


# ── Scanning logic ───────────────────────────────────────────────────────────

def should_scan_file(file_path: Path) -> bool:
    """Determine if a file should be scanned based on path and extension."""
    # Check excluded directories
    for part in file_path.parts:
        if part in EXCLUDE_DIRS:
            return False

    # Check excluded patterns
    for pattern in EXCLUDE_FILE_PATTERNS:
        if pattern.search(file_path.name):
            return False

    return True


def is_likely_binary(file_path: Path) -> bool:
    """Check if a file is likely binary by reading the first chunk."""
    try:
        with open(file_path, "rb") as f:
            chunk = f.read(1024)
        return b"\x00" in chunk  # Null bytes indicate binary
    except OSError:
        return True


def scan_file(file_path: Path, patterns: List[Tuple[str, Pattern[str], str]]) -> List[Finding]:
    """Scan a single file for secret patterns."""
    findings: List[Finding] = []

    if not should_scan_file(file_path):
        return findings

    if is_likely_binary(file_path):
        return findings

    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except (OSError, PermissionError) as e:
        print(f"  ⚠️  Cannot read {file_path}: {e}", file=sys.stderr)
        return findings

    for line_num, line in enumerate(lines, 1):
        stripped = line.rstrip("\n\r")
        if not stripped:
            continue

        for pattern_name, pattern_regex, severity in patterns:
            for match in pattern_regex.finditer(stripped):
                snippet = match.group()
                if len(snippet) > 80:
                    snippet = snippet[:40] + "..." + snippet[-37:]

                # Skip if the matched text is too short (likely false positive)
                if len(match.group()) < 8:
                    continue

                # Skip common false positives
                if is_false_positive(stripped, pattern_name):
                    continue

                findings.append(Finding(
                    file=str(file_path),
                    line=line_num,
                    column=match.start() + 1,
                    pattern=pattern_name,
                    severity=severity,
                    snippet=snippet,
                ))

                # Don't report multiple findings on the same line for same pattern
                break

    return findings


# ── False positive filtering ─────────────────────────────────────────────────

# Known false positive patterns
FP_TEMPLATE_VARS: List[str] = [
    "{{", "{%", "{{",
    "api_key", "api_secret", "password", "secret",
    "GOOGLE_API_KEY", "AWS_ACCESS_KEY",
    "example", "placeholder", "your-", "YOUR_",
]

FP_SAFE_VALUES: List[str] = [
    "your-actual-key-here",
    "changeme",
    "CHANGEME",
    "xxxxxxxx",
    ".......",
    "none",
    "None",
    "null",
]


def is_false_positive(line: str, pattern_name: str) -> bool:
    """Check if a finding is likely a false positive."""
    # Template variables or documentation patterns
    if "{{" in line or "{%" in line:
        if any(var in line.lower() for var in FP_TEMPLATE_VARS):
            return True

    # Safe/placeholder values
    for safe in FP_SAFE_VALUES:
        if safe in line.lower():
            return True

    # Commented-out lines
    stripped = line.strip()
    if stripped.startswith("#") or stripped.startswith("//") or stripped.startswith("/*"):
        # But still flag lines with actual secrets in comments
        if any(term in stripped.lower() for term in ["-----begin", "akia", "ghp_", "gho_"]):
            return False
        return True

    # Test fixtures
    if "test" in line.lower() and ("fixture" in line.lower() or "mock" in line.lower()):
        return True

    # Import statements
    if line.strip().startswith("import ") or line.strip().startswith("from "):
        return True

    return False


# ── Display ──────────────────────────────────────────────────────────────────

def print_findings(report: ScanReport, verbose: bool = False) -> None:
    """Print findings to stdout."""
    if not report.has_secrets:
        print("\n✅ No secrets detected!")
        return

    print(f"\n{'=' * 70}")
    print(f"  SECRET DETECTION REPORT")
    print(f"{'=' * 70}")
    print(f"  Files scanned:     {report.files_scanned}")
    print(f"  Files skipped:     {report.files_skipped}")
    print(f"  Total findings:    {len(report.findings)}")
    print(f"  {'CRITICAL':<15} {report.critical_count}")
    print(f"  {'HIGH':<15} {report.high_count}")
    print(f"  {'MEDIUM':<15} {report.medium_count}")
    print(f"  {'LOW':<15} {report.low_count}")
    print(f"{'=' * 70}")

    for finding in sorted(report.findings, key=lambda f: (-["CRITICAL", "HIGH", "MEDIUM", "LOW"].index(f.severity), f.file)):
        severity_color = {
            "CRITICAL": "🔴",
            "HIGH": "🟠",
            "MEDIUM": "🟡",
            "LOW": "🔵",
        }.get(finding.severity, "⚪")

        print(f"\n  {severity_color} [{finding.severity}] {finding.pattern}")
        print(f"     File:    {finding.file}")
        print(f"     Line:    {finding.line}")
        if verbose:
            print(f"     Snippet: {finding.snippet[:120]}")


# ── CLI ──────────────────────────────────────────────────────────────────────

def collect_files(path: Path) -> List[Path]:
    """Recursively collect all files to scan."""
    files: List[Path] = []
    try:
        for item in path.rglob("*"):
            if item.is_file() and should_scan_file(item):
                files.append(item)
    except PermissionError:
        pass
    return files


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Detect hardcoded secrets in the repository."
    )
    parser.add_argument(
        "--path",
        type=str,
        default=".",
        help="Path to scan (default: current directory)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Print detailed findings including snippets",
    )
    parser.add_argument(
        "--output", "-o",
        type=str,
        help="Output results as JSON to this path",
    )
    parser.add_argument(
        "--exclude",
        type=str,
        help="Additional comma-separated glob patterns to exclude",
    )
    parser.add_argument(
        "--fail-on",
        type=str,
        choices=["all", "critical", "high", "none"],
        default="high",
        help="Severity level that causes non-zero exit (default: high)",
    )
    parser.add_argument(
        "--quiet", "-q",
        action="store_true",
        help="Only output final result",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    scan_path = Path(args.path).resolve()

    if not scan_path.is_dir():
        print(f"❌ Path not found: {scan_path}")
        return 1

    if not args.quiet:
        print(f"🔍 Scanning: {scan_path}")
        print(f"   Patterns: {len(SECRET_PATTERNS)}")
        print(f"   Collecting files...")

    files = collect_files(scan_path)
    report = ScanReport(
        files_scanned=len(files),
        files_skipped=0,
    )

    if not args.quiet:
        print(f"   Scanning {len(files)} file(s)...")

    for file_path in files:
        findings = scan_file(file_path, SECRET_PATTERNS)
        for finding in findings:
            report.add_finding(finding)

    if not args.quiet:
        print_findings(report, verbose=args.verbose)
    else:
        if report.has_secrets:
            print(f"❌ {len(report.findings)} potential secret(s) detected")
        else:
            print("✅ No secrets detected")

    if args.output:
        output_path = Path(args.output)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)
        if args.verbose:
            print(f"\n📄 Results written to: {output_path}")

    # Determine exit code based on fail-on severity
    if args.fail_on == "none":
        return 0
    elif args.fail_on == "critical":
        return 1 if report.critical_count > 0 else 0
    elif args.fail_on == "high":
        return 1 if report.critical_count + report.high_count > 0 else 0
    else:  # all
        return 1 if report.has_secrets else 0


if __name__ == "__main__":
    sys.exit(main())
