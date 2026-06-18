"""Custom business rule engine powered by YAML rule definitions.

Supports expression-based rules, cross-column validation, complex conditional
logic, and loading rule sets from YAML files.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

import polars as pl
import yaml

from framework.core import QualityCheck, QualityResult, Severity
from framework.safe_eval import safe_eval, SafeExpressionError


# ---------------------------------------------------------------------------
# BusinessRuleCheck
# ---------------------------------------------------------------------------


class BusinessRuleCheck(QualityCheck):
    """Evaluate a collection of business rules defined in YAML against a
    DataFrame.

    Each rule can use one of four evaluation strategies:

    * **query** — Polars SQL ``SELECT COUNT(*)``-style query; the result is
      the number of failing rows.
    * **allowed_values** — ensures a column's values belong to a specified set.
    * **pattern** — validates a column against a regex (full match).
    * **expression** — Python expression evaluated per row (access columns by
      name). Return ``True`` for valid rows.

    Usage::

        check = BusinessRuleCheck.from_yaml("rules/custom_rules.yaml")
        result = check.run(df)
    """

    def __init__(
        self,
        rules: Optional[List[Dict[str, Any]]] = None,
        name: str = "BusinessRuleCheck",
    ) -> None:
        super().__init__()
        self.name = name
        self.rules = rules or []

    # ------------------------------------------------------------------
    # Factory
    # ------------------------------------------------------------------

    @classmethod
    def from_yaml(cls, path: str) -> "BusinessRuleCheck":
        """Load rules from a YAML file.

        Expected structure::

            rules:
              - name: "positive_prices"
                description: "All prices must be positive"
                severity: CRITICAL
                query: "SELECT COUNT(*) FROM {table} WHERE unit_price <= 0"

              - name: "order_status_valid"
                severity: WARNING
                column: status
                allowed_values: ["pending", "confirmed", "shipped"]
        """
        with open(path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        return cls(rules=data.get("rules", []))

    @classmethod
    def from_dicts(cls, rules: List[Dict[str, Any]]) -> "BusinessRuleCheck":
        """Create from a list of rule dicts (same structure as YAML)."""
        return cls(rules=rules)

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def run(self, df: pl.DataFrame, **kwargs: Any) -> QualityResult:
        """Evaluate all registered rules against *df*.

        Returns a single aggregate result. Individual rule results are
        stored in ``metadata["rule_results"]``.
        """
        total = df.height
        aggregate_failures: List[Dict[str, Any]] = []
        rule_results: List[Dict[str, Any]] = []

        for rule_def in self.rules:
            rule_result = self._evaluate_one(df, rule_def)
            rule_results.append(rule_result)
            if not rule_result["passed"]:
                aggregate_failures.append(
                    {
                        "rule": rule_def["name"],
                        "failures": rule_result.get("failures", []),
                    }
                )

        passed_all = all(r["passed"] for r in rule_results)
        failed_count = sum(1 for r in rule_results if not r["passed"])

        return QualityResult(
            check_name=self.name,
            check_type="BusinessRuleCheck",
            severity=Severity.CRITICAL if failed_count > 0 else Severity.WARNING,
            passed=passed_all,
            metric_value=float(failed_count),
            detail=(
                f"{len(self.rules)} rules evaluated: "
                f"{len(self.rules) - failed_count} passed, "
                f"{failed_count} failed"
            ),
            failures=aggregate_failures,
            metadata={"rule_results": rule_results},
        )

    # ------------------------------------------------------------------
    # Single rule evaluation
    # ------------------------------------------------------------------

    def _evaluate_one(
        self, df: pl.DataFrame, rule: Dict[str, Any]
    ) -> Dict[str, Any]:
        name = rule.get("name", "unnamed")
        sev = Severity(rule.get("severity", "WARNING"))
        threshold = rule.get("threshold", 0)

        result: Dict[str, Any] = {
            "name": name,
            "severity": sev.value,
            "passed": True,
            "failures": [],
            "num_failures": 0,
        }

        # Strategy: query
        if query := rule.get("query"):
            return self._eval_query(df, rule, query, result)

        # Strategy: allowed_values
        if "allowed_values" in rule and rule.get("column"):
            return self._eval_allowed_values(df, rule, result)

        # Strategy: pattern
        if "pattern" in rule and rule.get("column"):
            return self._eval_pattern(df, rule, result)

        # Strategy: expression
        if "expression" in rule:
            return self._eval_expression(df, rule, result)

        # Unknown / no-op
        result["detail"] = f"Rule '{name}' has no recognised evaluation strategy"
        return result

    # ------------------------------------------------------------------
    # Evaluation strategies
    # ------------------------------------------------------------------

    def _eval_query(
        self, df: pl.DataFrame, rule: Dict[str, Any], query: str, result: Dict[str, Any]
    ) -> Dict[str, Any]:
        rendered = query.format(table="self")
        try:
            result_df = df.sql(rendered)
            num = int(result_df.select(pl.all().first()).to_series()[0])
        except Exception as exc:
            result["passed"] = False
            result["detail"] = f"SQL error: {exc}"
            return result

        result["num_failures"] = num
        result["passed"] = num <= rule.get("threshold", 0)
        result["detail"] = f"Query returned {num} failures"
        return result

    def _eval_allowed_values(
        self, df: pl.DataFrame, rule: Dict[str, Any], result: Dict[str, Any]
    ) -> Dict[str, Any]:
        col = rule["column"]
        allowed = set(rule["allowed_values"])

        if col not in df.columns:
            result["passed"] = False
            result["detail"] = f"Column '{col}' not found"
            return result

        mask = ~df[col].is_in(list(allowed))
        bad = df.filter(mask)
        num = bad.height
        result["num_failures"] = num
        result["passed"] = num <= rule.get("threshold", 0)
        result["failures"] = bad.select([pl.col(col)]).to_dicts()[:20]
        result["detail"] = f"Column '{col}': {num} values not in allowed set"
        return result

    def _eval_pattern(
        self, df: pl.DataFrame, rule: Dict[str, Any], result: Dict[str, Any]
    ) -> Dict[str, Any]:
        col = rule["column"]
        pattern = rule["pattern"]

        if col not in df.columns:
            result["passed"] = False
            result["detail"] = f"Column '{col}' not found"
            return result

        if df[col].dtype != pl.Utf8:
            result["passed"] = True
            result["detail"] = f"Column '{col}' is not string type — skipped"
            return result

        compiled = re.compile(pattern)
        full_pattern = f"^{pattern}$"
        mask = ~df[col].str.contains(full_pattern)
        bad = df.filter(mask)
        num = bad.height
        result["num_failures"] = num
        result["passed"] = num <= rule.get("threshold", 0)
        result["failures"] = bad.select([pl.col(col)]).to_dicts()[:20]
        result["detail"] = f"Column '{col}': {num} values don't match pattern"
        return result

    def _eval_expression(
        self, df: pl.DataFrame, rule: Dict[str, Any], result: Dict[str, Any]
    ) -> Dict[str, Any]:
        expression = rule["expression"]
        try:
            # Quick syntax validation
            compile(expression, "<rule>", "eval")
        except SyntaxError as exc:
            result["passed"] = False
            result["detail"] = f"Expression syntax error: {exc}"
            return result

        num = 0
        failures: List[Dict[str, Any]] = []
        for row in df.iter_rows(named=True):
            try:
                valid = safe_eval(expression, row)
            except (SafeExpressionError, Exception):
                valid = False
            if not valid:
                num += 1
                if len(failures) < 20:
                    failures.append(row)

        result["num_failures"] = num
        result["passed"] = num <= rule.get("threshold", 0)
        result["failures"] = failures
        result["detail"] = f"Expression '{expression}': {num} failures"
        return result
