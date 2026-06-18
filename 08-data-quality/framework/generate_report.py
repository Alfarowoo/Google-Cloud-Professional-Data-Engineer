"""Report generator for data quality checks.

Produces three output formats:

* **JSON** — machine-readable structured report.
* **HTML** — rich visual report with charts (severity breakdown, pass/fail,
  trend).
* **Markdown** — lightweight summary suitable for CI / PR comments.
"""

from __future__ import annotations

import datetime
from datetime import UTC
import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from framework.core import QualityReport, Severity
from framework.metrics import QualityMetrics


# ---------------------------------------------------------------------------
# ReportData — intermediate model
# ---------------------------------------------------------------------------


@dataclass
class ReportData:
    """Aggregated data used by all renderers."""

    dataset: str
    timestamp: str
    duration_seconds: float

    total_checks: int
    passed_checks: int
    failed_checks: int
    pass_rate: float

    severity_counts: Dict[str, int]
    failures_by_severity: Dict[str, int]

    metrics: Dict[str, Any]
    results: List[Dict[str, Any]]

    trend_direction: str = "stable"
    trend_previous: Optional[float] = None

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def from_report(
        cls,
        report: QualityReport,
        metrics: Optional[QualityMetrics] = None,
    ) -> "ReportData":
        if metrics is None:
            metrics = QualityMetrics.from_report(report)

        return cls(
            dataset=report.dataset,
            timestamp=datetime.datetime.now(UTC).isoformat(),
            duration_seconds=report.duration_seconds(),
            total_checks=report.total_checks,
            passed_checks=report.passed_checks,
            failed_checks=report.failed_checks,
            pass_rate=report.pass_rate,
            severity_counts=report.severity_counts,
            failures_by_severity=report.failures_by_severity,
            metrics=metrics.to_dict(),
            results=report.to_dicts(),
            trend_direction=metrics.trend_direction(),
            trend_previous=metrics.trend_previous,
        )


# ---------------------------------------------------------------------------
# ReportGenerator
# ---------------------------------------------------------------------------


class ReportGenerator:
    """Generate quality reports in JSON, HTML, and Markdown formats.

    Usage::

        gen = ReportGenerator(report, metrics, output_dir="reports/")
        gen.generate_json()
        gen.generate_html()
        gen.generate_markdown()
    """

    def __init__(
        self,
        report: QualityReport,
        metrics: Optional[QualityMetrics] = None,
        output_dir: str = "reports",
    ) -> None:
        self.report = report
        self.metrics = metrics or QualityMetrics.from_report(report)
        self.output_dir = output_dir
        self.data = ReportData.from_report(report, self.metrics)

    # ------------------------------------------------------------------
    # JSON
    # ------------------------------------------------------------------

    def generate_json(self, path: Optional[str] = None) -> str:
        """Write a machine-readable JSON report. Returns the file path."""
        if path is None:
            ts = datetime.datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
            path = os.path.join(self.output_dir, f"dq_report_{ts}.json")

        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self._json_payload(), fh, indent=2, default=str)
        return path

    def _json_payload(self) -> Dict[str, Any]:
        return {
            "dataset": self.data.dataset,
            "timestamp": self.data.timestamp,
            "duration_seconds": self.data.duration_seconds,
            "summary": {
                "total_checks": self.data.total_checks,
                "passed": self.data.passed_checks,
                "failed": self.data.failed_checks,
                "pass_rate": round(self.data.pass_rate, 4),
            },
            "severity": {
                "counts": self.data.severity_counts,
                "failures_by_severity": self.data.failures_by_severity,
            },
            "metrics": self.data.metrics,
            "results": self.data.results,
        }

    # ------------------------------------------------------------------
    # HTML
    # ------------------------------------------------------------------

    def generate_html(self, path: Optional[str] = None) -> str:
        """Write a rich HTML report with inline charts. Returns the file path."""
        if path is None:
            ts = datetime.datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
            path = os.path.join(self.output_dir, f"dq_report_{ts}.html")

        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        html = self._render_html()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(html)
        return path

    def _render_html(self) -> str:
        d = self.data

        # Helper: severity colour
        def sev_color(sev: str) -> str:
            return {"CRITICAL": "#dc3545", "WARNING": "#ffc107", "SUGGESTION": "#17a2b8"}.get(sev, "#6c757d")

        rows_html = ""
        for r in d.results:
            color = sev_color(r["severity"])
            badge = f"<span class='badge' style='background:{color}'>{r['severity']}</span>"
            icon = "✅" if r["passed"] else "❌"
            rows_html += f"""
            <tr>
                <td>{icon}</td>
                <td>{r['check_name']}</td>
                <td>{r['check_type']}</td>
                <td>{badge}</td>
                <td>{'PASS' if r['passed'] else 'FAIL'}</td>
                <td>{r.get('metric_value', '—')}</td>
                <td>{r['detail'][:80]}</td>
                <td>{r['execution_time_ms']}ms</td>
            </tr>"""

        # Trend arrow
        trend_arrow = {"up": "📈", "down": "📉", "stable": "➡️"}.get(d.trend_direction, "")

        # Build chart data as JS arrays
        labels_js = json.dumps(list(d.severity_counts.keys()))
        counts_js = json.dumps(list(d.severity_counts.values()))
        fail_labels_js = json.dumps(list(d.failures_by_severity.keys()))
        fail_counts_js = json.dumps(list(d.failures_by_severity.values()))

        metrics_js = json.dumps(d.metrics, indent=2)

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Data Quality Report — {d.dataset}</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #f8f9fa; color: #333; padding: 2rem; }}
.container {{ max-width: 1400px; margin: 0 auto; }}
h1 {{ font-size: 1.8rem; margin-bottom: 0.25rem; }}
.subtitle {{ color: #6c757d; margin-bottom: 2rem; }}
.summary-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 1rem; margin-bottom: 2rem; }}
.card {{ background: #fff; border-radius: 8px; padding: 1.25rem; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
.card h3 {{ font-size: 0.85rem; text-transform: uppercase; color: #6c757d; margin-bottom: 0.5rem; }}
.card .value {{ font-size: 2rem; font-weight: 700; }}
.card .value.pass {{ color: #28a745; }}
.card .value.fail {{ color: #dc3545; }}
.card .value.warn {{ color: #ffc107; }}
.charts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1.5rem; margin-bottom: 2rem; }}
.chart-card {{ background: #fff; border-radius: 8px; padding: 1.25rem; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
.chart-card h3 {{ margin-bottom: 0.75rem; }}
.chart-card canvas {{ max-height: 280px; }}
.metrics {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 1rem; margin-bottom: 2rem; }}
.metric {{ text-align: center; background: #fff; border-radius: 8px; padding: 1rem; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
.metric .label {{ font-size: 0.8rem; color: #6c757d; text-transform: uppercase; }}
.metric .score {{ font-size: 1.5rem; font-weight: 700; }}
.metric .score.high {{ color: #28a745; }}
.metric .score.medium {{ color: #ffc107; }}
.metric .score.low {{ color: #dc3545; }}
.trend {{ font-size: 0.9rem; color: #6c757d; }}
table {{ width: 100%; border-collapse: collapse; background: #fff; border-radius: 8px; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
th {{ background: #343a40; color: #fff; padding: 0.75rem; text-align: left; font-size: 0.85rem; text-transform: uppercase; }}
td {{ padding: 0.65rem 0.75rem; border-bottom: 1px solid #e9ecef; font-size: 0.9rem; }}
tr:hover {{ background: #f1f3f5; }}
.badge {{ display: inline-block; padding: 0.2em 0.5em; border-radius: 4px; color: #fff; font-size: 0.75rem; font-weight: 600; }}
pre {{ background: #f4f4f4; padding: 1rem; border-radius: 4px; overflow-x: auto; font-size: 0.85rem; }}
</style>
</head>
<body>
<div class="container">
    <h1>🔍 Data Quality Report</h1>
    <p class="subtitle">
        Dataset: <strong>{d.dataset}</strong> &middot;
        {d.timestamp} &middot;
        Duration: {d.duration_seconds:.1f}s
        <span class="trend">{trend_arrow} {d.trend_direction}</span>
    </p>

    <!-- Summary cards -->
    <div class="summary-grid">
        <div class="card">
            <h3>Total Checks</h3>
            <div class="value">{d.total_checks}</div>
        </div>
        <div class="card">
            <h3>Passed</h3>
            <div class="value pass">{d.passed_checks}</div>
        </div>
        <div class="card">
            <h3>Failed</h3>
            <div class="value fail">{d.failed_checks}</div>
        </div>
        <div class="card">
            <h3>Pass Rate</h3>
            <div class="value" style="color:{'#28a745' if d.pass_rate >= 0.8 else '#ffc107' if d.pass_rate >= 0.5 else '#dc3545'}">
                {d.pass_rate:.1%}
            </div>
        </div>
    </div>

    <!-- Charts -->
    <div class="charts">
        <div class="chart-card">
            <h3>Severity Distribution</h3>
            <canvas id="chartSeverity"></canvas>
        </div>
        <div class="chart-card">
            <h3>Failures by Severity</h3>
            <canvas id="chartFailures"></canvas>
        </div>
    </div>

    <!-- DQ Score metrics -->
    <h2>Quality Scores</h2>
    <div class="metrics">
        <div class="metric">
            <div class="label">Overall DQ</div>
            <div class="score {'high' if d.metrics.get('overall', 0) >= 0.9 else 'medium' if d.metrics.get('overall', 0) >= 0.7 else 'low'}">
                {d.metrics.get('overall', 0):.1%}
            </div>
        </div>
        <div class="metric">
            <div class="label">Completeness</div>
            <div class="score {'high' if d.metrics.get('completeness', 0) >= 0.9 else 'medium' if d.metrics.get('completeness', 0) >= 0.7 else 'low'}">
                {d.metrics.get('completeness', 0):.1%}
            </div>
        </div>
        <div class="metric">
            <div class="label">Accuracy</div>
            <div class="score {'high' if d.metrics.get('accuracy', 0) >= 0.9 else 'medium' if d.metrics.get('accuracy', 0) >= 0.7 else 'low'}">
                {d.metrics.get('accuracy', 0):.1%}
            </div>
        </div>
        <div class="metric">
            <div class="label">Consistency</div>
            <div class="score {'high' if d.metrics.get('consistency', 0) >= 0.9 else 'medium' if d.metrics.get('consistency', 0) >= 0.7 else 'low'}">
                {d.metrics.get('consistency', 0):.1%}
            </div>
        </div>
        <div class="metric">
            <div class="label">Timeliness</div>
            <div class="score {'high' if d.metrics.get('timeliness', 0) >= 0.9 else 'medium' if d.metrics.get('timeliness', 0) >= 0.7 else 'low'}">
                {d.metrics.get('timeliness', 0):.1%}
            </div>
        </div>
    </div>

    <!-- Results table -->
    <h2>Check Results</h2>
    <table>
        <thead>
            <tr>
                <th></th>
                <th>Check</th>
                <th>Type</th>
                <th>Severity</th>
                <th>Status</th>
                <th>Metric</th>
                <th>Detail</th>
                <th>Time</th>
            </tr>
        </thead>
        <tbody>
            {rows_html}
        </tbody>
    </table>

    <!-- Trend metadata -->
    <h2 style="margin-top:2rem;">Metrics Snapshot</h2>
    <pre>{metrics_js}</pre>
</div>

<script>
const sevCtx = document.getElementById('chartSeverity').getContext('2d');
new Chart(sevCtx, {{
    type: 'doughnut',
    data: {{
        labels: {labels_js},
        datasets: [{{
            data: {counts_js},
            backgroundColor: ['#dc3545', '#ffc107', '#17a2b8'],
        }}]
    }},
    options: {{ responsive: true, plugins: {{ legend: {{ position: 'bottom' }} }} }}
}});

const failCtx = document.getElementById('chartFailures').getContext('2d');
new Chart(failCtx, {{
    type: 'bar',
    data: {{
        labels: {fail_labels_js},
        datasets: [{{
            label: 'Failures',
            data: {fail_counts_js},
            backgroundColor: ['#dc3545', '#ffc107', '#17a2b8'],
        }}]
    }},
    options: {{
        responsive: true,
        plugins: {{ legend: {{ display: false }} }},
        scales: {{ y: {{ beginAtZero: true, ticks: {{ stepSize: 1 }} }} }}
    }}
}});
</script>
</body>
</html>"""

    # ------------------------------------------------------------------
    # Markdown
    # ------------------------------------------------------------------

    def generate_markdown(self, path: Optional[str] = None) -> str:
        """Write a Markdown summary. Returns the file path."""
        if path is None:
            ts = datetime.datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
            path = os.path.join(self.output_dir, f"dq_report_{ts}.md")

        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        md = self._render_markdown()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(md)
        return path

    def _render_markdown(self) -> str:
        d = self.data
        lines = [
            f"# Data Quality Report — `{d.dataset}`",
            "",
            f"**Timestamp:** {d.timestamp}  ",
            f"**Duration:** {d.duration_seconds:.1f}s  ",
            f"**Trend:** {d.trend_direction} (previous: {d.trend_previous or 'N/A'})",
            "",
            "## Summary",
            "",
            f"| Metric | Value |",
            "|--------|-------|",
            f"| Total Checks | {d.total_checks} |",
            f"| Passed | {d.passed_checks} |",
            f"| Failed | {d.failed_checks} |",
            f"| Pass Rate | {d.pass_rate:.1%} |",
            "",
            "### Failures by Severity",
            "",
        ]
        for sev, count in d.failures_by_severity.items():
            lines.append(f"- **{sev}**: {count}")
        lines.append("")

        # Quality Scores
        lines.extend([
            "## Quality Scores",
            "",
            f"| Dimension | Score |",
            "|-----------|-------|",
        ])
        for dim in ["overall", "completeness", "accuracy", "consistency", "timeliness"]:
            score = d.metrics.get(dim, 0)
            bar = "█" * int(score * 20) + "░" * (20 - int(score * 20))
            lines.append(f"| {dim.capitalize()} | {score:.1%} {bar} |")
        lines.append("")

        # Per-check results
        lines.extend([
            "## Check Results",
            "",
            "| Status | Check | Type | Severity | Detail |",
            "|--------|-------|------|----------|--------|",
        ])
        for r in d.results:
            icon = "✅" if r["passed"] else "❌"
            detail = r["detail"][:60]
            lines.append(
                f"| {icon} | {r['check_name']} | {r['check_type']} | "
                f"{r['severity']} | {detail} |"
            )

        lines.append("")
        return "\n".join(lines)
