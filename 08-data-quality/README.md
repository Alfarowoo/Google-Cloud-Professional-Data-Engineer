# Data Quality Framework

Enterprise-grade data quality validation framework built for Google Cloud Data
Engineering pipelines. Runs entirely **100% locally** using **Python 3.12** and
**Polars** — no cloud dependencies, no external databases, no vendor lock-in.

---

## Framework Overview

```
QualityRunner
  ├── NullCheck          — Column-level null rate & cross-column correlation
  ├── DuplicateCheck     — Exact, key-based, and fuzzy (Levenshtein) dedup
  ├── SchemaCheck        — Column names, types, order, coercion, drift
  ├── RangeCheck         — Numeric, date, string-length, regex pattern
  ├── ReferentialIntegrityCheck — FK validation & orphan detection
  └── BusinessRuleCheck  — YAML-powered rule engine (query / allowed_values /
                           pattern / expression)
        ↓
  QualityReport          — Collects & summarises results with severity levels
        ↓
  ReportGenerator        — JSON (machine) + HTML (charts) + Markdown (summary)
  AlertManager           — Console + file dispatch with threshold escalation
```

---

## Quick Start

```bash
# Install dependencies
pip install polars pyyaml rapidfuzz

# Run against a dataset (Parquet or CSV)
python run.py --dataset path/to/data

# With custom business rules
python run.py --dataset path/to/data --rules rules/custom_rules.yaml

# Generate specific report formats
python run.py --dataset path/to/data --format json html

# Set alert severity threshold
python run.py --dataset path/to/data --severity CRITICAL
```

---

## Check Types

### NullCheck
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `columns` | `list[str]` | All columns | Columns to inspect |
| `threshold` | `float` | `0.0` | Max allowed null rate (0..1) |
| `compute_correlation` | `bool` | `False` | Compute cross-column null correlation |

### DuplicateCheck
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `mode` | `str` | `"exact"` | `"exact"`, `"key"`, or `"fuzzy"` |
| `key_columns` | `list[str]` | `[]` | Columns for key/fuzzy mode |
| `threshold` | `float` | `0.0` | Max duplicate proportion (0..1) |

### SchemaCheck
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `expected_schema` | `list[tuple]` | `[]` | `[(name, dtype), ...]` |
| `required_columns` | `list[str]` | `[]` | Columns that must be present |
| `previous_schema` | `list[tuple]` | `None` | Previous snapshot for drift detection |

### RangeCheck
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `column` | `str` | `""` | Target column |
| `min_value` / `max_value` | `float` | `None` | Numeric bounds |
| `percentile_range` | `tuple` | `None` | `(lower_pct, upper_pct)` |
| `min_date` / `max_date` | `str` | `None` | Date bounds (ISO 8601) |
| `min_length` / `max_length` | `int` | `None` | String length bounds |
| `pattern` | `str` | `None` | Regex (full match) |
| `threshold` | `float` | `0.0` | Max failure proportion |

### ReferentialIntegrityCheck
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `child_column` | `str` | `""` | Child (FK) column |
| `parent_column` | `str` | `""` | Parent (PK) column |
| `parent_df` | `DataFrame` | `None` | Parent reference table |
| `threshold` | `float` | `0.0` | Max orphan proportion |

### BusinessRuleCheck
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `rules` | `list[dict]` | `[]` | Rule definitions |
| `from_yaml(path)` | Factory | — | Load rules from YAML |

---

## Rule Definition (YAML)

Rules support four evaluation strategies:

```yaml
rules:
  # 1. SQL-style query
  - name: "positive_prices"
    severity: CRITICAL
    query: "SELECT COUNT(*) FROM {table} WHERE unit_price <= 0"

  # 2. Allowed values set
  - name: "order_status_valid"
    severity: WARNING
    column: status
    allowed_values: ["pending", "confirmed", "shipped", "delivered", "cancelled"]

  # 3. Regex pattern
  - name: "email_format"
    severity: WARNING
    column: email
    pattern: "^.*@.*\\..*$"

  # 4. Python expression (per row)
  - name: "profit_margin_range"
    severity: CRITICAL
    expression: "margin >= -0.10 and margin <= 0.90"
```

---

## Quality Scores

The framework computes five quality dimensions:

| Dimension | Weight | Description |
|-----------|--------|-------------|
| **Completeness** | 35% | Proportion of non-null values |
| **Accuracy** | 30% | Pass rate of range, referential, and business-rule checks |
| **Consistency** | 20% | Pass rate of schema, type, and duplicate checks |
| **Timeliness** | 15% | Pass rate of date-range checks |
| **Overall DQ** | — | Weighted average of all dimensions |

Trend tracking compares the current overall score against the previous run
(loaded from a JSON history file).

---

## Reports

Three output formats:

| Format | File | Use Case |
|--------|------|----------|
| **JSON** | `dq_report_<timestamp>.json` | Machine-readable, programmatic consumption |
| **HTML** | `dq_report_<timestamp>.html` | Visual report with Chart.js doughnut + bar charts |
| **Markdown** | `dq_report_<timestamp>.md` | Quick overview, CI / PR comments |

HTML report features:
- Summary cards (total checks, passed, failed, pass rate)
- Severity distribution doughnut chart
- Failures-by-severity bar chart
- Five-dimension quality score dashboard with colour coding
- Full results table with severity badges

---

## Alerts

The `AlertManager` dispatches alerts on failed checks:

| Alert Level | Trigger |
|-------------|---------|
| 🔴 CRITICAL | CRITICAL severity + 10+ failures |
| 🟠 HIGH | CRITICAL severity (any) |
| 🟡 MEDIUM | WARNING severity (any) |
| 🔵 LOW | SUGGESTION severity |

Alerts are delivered to **console** (rich formatted) and/or **file** (JSON
append log).

---

## Architecture

```
08-data-quality/
├── framework/
│   ├── __init__.py          # Package exports
│   ├── core.py              # QualityCheck, QualityResult, QualityReport, QualityRunner
│   ├── metrics.py           # QualityMetrics (5 dimension scores)
│   ├── alerts.py            # AlertManager (console + file dispatch)
│   ├── generate_report.py   # ReportGenerator (JSON / HTML / MD)
│   ├── run_checks.py        # Convenience runner
│   └── checks/
│       ├── __init__.py
│       ├── null_check.py
│       ├── duplicate_check.py
│       ├── schema_check.py
│       ├── range_check.py
│       ├── referential_integrity.py
│       └── business_rule.py
├── rules/
│   └── custom_rules.yaml    # Pre-built business rules
├── reports/                 # Generated report output
├── tests/
│   ├── __init__.py
│   ├── sample_data.py       # Shared test DataFrames
│   ├── test_null_check.py
│   ├── test_duplicate_check.py
│   ├── test_schema_check.py
│   ├── test_range_check.py
│   ├── test_referential_integrity.py
│   ├── test_business_rule.py
│   └── test_integration.py  # Full pipeline tests
├── run.py                   # CLI entry point
└── README.md
```

---

## Extending

Add a new check type by subclassing `QualityCheck`:

```python
from framework.core import QualityCheck, QualityResult, Severity

class MyCustomCheck(QualityCheck):
    def __init__(self, threshold: float = 0.0):
        super().__init__()
        self.name = "MyCustomCheck"
        self.threshold = threshold

    def run(self, df: pl.DataFrame, **kwargs) -> QualityResult:
        # Your validation logic here
        ...
        return QualityResult(
            check_name=self.name,
            check_type="MyCustomCheck",
            severity=Severity.WARNING,
            passed=passed,
            metric_value=...,
            detail="...",
        )
```

Register it with the runner:

```python
runner.register_check(MyCustomCheck(threshold=0.1))
```

---

## Requirements

- Python ≥ 3.12
- [Polars](https://pola.rs)
- [PyYAML](https://pyyaml.org)
- [rapidfuzz](https://github.com/maxbachmann/rapidfuzz) (fuzzy matching)

```bash
pip install polars pyyaml rapidfuzz
```
