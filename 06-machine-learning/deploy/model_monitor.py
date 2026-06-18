"""
Model Monitoring Module.

Provides production monitoring capabilities:
  - Prediction drift detection (distribution comparison)
  - Feature drift detection (PSI, KS-test)
  - Performance decay tracking over time
  - Alert threshold configuration

Simulates a production monitoring system (e.g., Vertex AI Model Monitor,
WhyLabs, Evidently AI) for local portfolio demonstration.
"""

import json
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
from typing import Any

from scipy import stats as scipy_stats

from deploy.schema import DriftMetric, ModelPerformanceSnapshot


BASE_DIR = Path(__file__).parent.parent
MONITORING_DIR = BASE_DIR / "monitoring_data"
MONITORING_DIR.mkdir(parents=True, exist_ok=True)


# ──────────────────────────────────────────────
# 1. Drift Detection Utilities
# ──────────────────────────────────────────────

def compute_psi(expected: np.ndarray, actual: np.ndarray, n_bins: int = 10) -> float:
    """
    Compute Population Stability Index (PSI).

    Measures how much a distribution has shifted relative to a reference.
    PSI < 0.1: no significant change
    PSI 0.1-0.25: moderate change
    PSI > 0.25: significant shift (requires investigation)

    Parameters
    ----------
    expected : np.ndarray
        Reference distribution (training data).
    actual : np.ndarray
        Current distribution (production data).
    n_bins : int
        Number of bins for discretization.

    Returns
    -------
    float: PSI value.
    """
    # Determine bin edges from expected (with quantile-based bins)
    min_val = min(expected.min(), actual.min())
    max_val = max(expected.max(), actual.max())

    if min_val == max_val:
        return 0.0

    # Use quantile-based bins for better sensitivity
    percentiles = np.linspace(0, 100, n_bins + 1)
    # Clip to avoid extreme values
    edges = np.percentile(
        expected.clip(min_val, max_val),
        percentiles.clip(0, 100),
    )
    edges[0] = -np.inf
    edges[-1] = np.inf

    expected_binned = np.clip(np.digitize(expected, edges[1:-1]), 0, n_bins - 1)
    actual_binned = np.clip(np.digitize(actual, edges[1:-1]), 0, n_bins - 1)

    psi = 0.0
    for i in range(n_bins):
        p_i = np.mean(expected_binned == i) + 1e-10  # smooth zero values
        q_i = np.mean(actual_binned == i) + 1e-10
        psi += (p_i - q_i) * np.log(p_i / q_i)

    return float(psi)


def compute_ks_test(expected: np.ndarray, actual: np.ndarray) -> dict:
    """
    Compute Kolmogorov-Smirnov test between two distributions.

    Parameters
    ----------
    expected : np.ndarray
        Reference distribution.
    actual : np.ndarray
        Current distribution.

    Returns
    -------
    dict with ks_statistic and p_value.
    """
    statistic, p_value = scipy_stats.ks_2samp(expected, actual)
    return {
        "ks_statistic": float(statistic),
        "p_value": float(p_value),
        "significant": p_value < 0.05,
    }


def compute_earth_movers_distance(expected: np.ndarray, actual: np.ndarray) -> float:
    """
    Compute Earth Mover's Distance (Wasserstein) between two distributions.

    Parameters
    ----------
    expected : np.ndarray
        Reference distribution.
    actual : np.ndarray
        Current distribution.

    Returns
    -------
    float: EMD value.
    """
    return float(scipy_stats.wasserstein_distance(expected, actual))


# ──────────────────────────────────────────────
# 2. Feature Drift Detection
# ──────────────────────────────────────────────

class FeatureDriftDetector:
    """
    Detect drift in feature distributions between reference and current data.

    Monitors each feature using PSI and KS-test thresholds.
    """

    def __init__(
        self,
        psi_threshold: float = 0.2,
        ks_threshold: float = 0.1,
    ):
        """
        Parameters
        ----------
        psi_threshold : float
            PSI above this triggers an alert.
        ks_threshold : float
            KS statistic above this triggers an alert.
        """
        self.psi_threshold = psi_threshold
        self.ks_threshold = ks_threshold
        self.reference_stats: dict[str, dict] = {}

    def fit_reference(self, reference_data: pd.DataFrame) -> None:
        """
        Fit reference distribution statistics.

        Parameters
        ----------
        reference_data : pd.DataFrame
            Training/reference feature data.
        """
        for col in reference_data.columns:
            series = reference_data[col].dropna().values
            if len(series) == 0:
                continue

            self.reference_stats[col] = {
                "values": series,
                "mean": float(series.mean()),
                "std": float(series.std()),
                "p25": float(np.percentile(series, 25)),
                "p50": float(np.percentile(series, 50)),
                "p75": float(np.percentile(series, 75)),
            }

    def detect_drift(
        self,
        current_data: pd.DataFrame,
    ) -> list[DriftMetric]:
        """
        Detect feature drift in current data relative to reference.

        Parameters
        ----------
        current_data : pd.DataFrame
            Current production feature data.

        Returns
        -------
        list of DriftMetric objects for drifted features.
        """
        drift_metrics: list[DriftMetric] = []

        for col in current_data.columns:
            if col not in self.reference_stats:
                continue

            ref_values = self.reference_stats[col]["values"]
            curr_values = current_data[col].dropna().values

            if len(curr_values) == 0:
                continue

            # PSI
            psi = compute_psi(ref_values, curr_values)
            psi_alert = psi > self.psi_threshold
            drift_metrics.append(DriftMetric(
                metric_name="psi",
                feature_name=col,
                value=round(psi, 4),
                threshold=self.psi_threshold,
                alert_triggered=psi_alert,
                timestamp=datetime.utcnow().isoformat(),
            ))

            # KS-test
            ks_result = compute_ks_test(ref_values, curr_values)
            ks_alert = ks_result["ks_statistic"] > self.ks_threshold
            drift_metrics.append(DriftMetric(
                metric_name="ks_statistic",
                feature_name=col,
                value=round(ks_result["ks_statistic"], 4),
                threshold=self.ks_threshold,
                alert_triggered=ks_alert,
                timestamp=datetime.utcnow().isoformat(),
            ))

        return drift_metrics


# ──────────────────────────────────────────────
# 3. Prediction Drift Detection
# ──────────────────────────────────────────────

class PredictionDriftDetector:
    """
    Detect drift in model predictions over time.

    Compares the distribution of recent predictions to the training distribution.
    """

    def __init__(self, psi_threshold: float = 0.2):
        self.psi_threshold = psi_threshold
        self.reference_predictions: np.ndarray | None = None

    def fit_reference(self, predictions: np.ndarray) -> None:
        """Store reference prediction distribution."""
        self.reference_predictions = predictions

    def detect_drift(self, current_predictions: np.ndarray) -> list[DriftMetric]:
        """
        Detect drift in current predictions.

        Parameters
        ----------
        current_predictions : np.ndarray
            Recent model predictions.

        Returns
        -------
        list of DriftMetric objects.
        """
        metrics: list[DriftMetric] = []

        if self.reference_predictions is None:
            return metrics

        # PSI
        psi = compute_psi(self.reference_predictions, current_predictions)
        metrics.append(DriftMetric(
            metric_name="psi",
            feature_name="predictions",
            value=round(psi, 4),
            threshold=self.psi_threshold,
            alert_triggered=psi > self.psi_threshold,
            timestamp=datetime.utcnow().isoformat(),
        ))

        # KS-test
        ks_result = compute_ks_test(self.reference_predictions, current_predictions)
        metrics.append(DriftMetric(
            metric_name="ks_statistic",
            feature_name="predictions",
            value=round(ks_result["ks_statistic"], 4),
            threshold=0.1,
            alert_triggered=ks_result["significant"],
            timestamp=datetime.utcnow().isoformat(),
        ))

        return metrics


# ──────────────────────────────────────────────
# 4. Performance Decay Tracking
# ──────────────────────────────────────────────

class PerformanceTracker:
    """
    Track model performance metrics over time and detect decay.

    Maintains a local history of performance snapshots and compares
    against a baseline to detect significant degradation.
    """

    def __init__(self, model_name: str, alert_threshold_pct: float = 20.0):
        """
        Parameters
        ----------
        model_name : str
            Model to track.
        alert_threshold_pct : float
            Percentage degradation threshold for alert.
        """
        self.model_name = model_name
        self.alert_threshold_pct = alert_threshold_pct
        self.history: list[ModelPerformanceSnapshot] = []
        self._history_file = MONITORING_DIR / f"{model_name}_performance.json"

        # Load existing history
        if self._history_file.exists():
            try:
                data = json.loads(self._history_file.read_text(encoding="utf-8"))
                for item in data:
                    self.history.append(ModelPerformanceSnapshot(**item))
            except Exception:
                pass

    def log_snapshot(self, snapshot: ModelPerformanceSnapshot) -> None:
        """Log a performance snapshot and check for decay."""
        self.history.append(snapshot)
        self._persist()

        if snapshot.alert_triggered:
            print(f"  ⚠ ALERT: {self.model_name} — {snapshot.metric_name} "
                  f"degraded by {snapshot.drift_percentage:+.1f}% "
                  f"(current: {snapshot.metric_value:.4f}, "
                  f"baseline: {snapshot.baseline_value:.4f})")

    def get_recent_performance(self, n_last: int = 5) -> list[ModelPerformanceSnapshot]:
        """Get the N most recent performance snapshots."""
        return self.history[-n_last:]

    def get_decay_trend(self, metric_name: str = "mae") -> dict:
        """
        Analyze performance decay trend for a specific metric.

        Returns
        -------
        dict with slope, trend_direction, and alert status.
        """
        relevant = [s for s in self.history if s.metric_name == metric_name]
        if len(relevant) < 3:
            return {"trend": "insufficient_data", "slope": 0.0, "alert": False}

        values = [s.metric_value for s in relevant]

        # Simple linear regression for trend
        x = np.arange(len(values))
        slope, _ = np.polyfit(x, values, 1)

        trend = "improving" if slope < 0 else "degrading" if slope > 0 else "stable"
        alert = slope > 0 and (slope / (values[0] + 1e-8) * 100 * len(values)) > self.alert_threshold_pct

        return {
            "trend": trend,
            "slope": round(float(slope), 4),
            "alert": alert,
            "data_points": len(values),
        }

    def _persist(self) -> None:
        """Save history to disk."""
        data = [s.to_dict() for s in self.history]
        self._history_file.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


# ──────────────────────────────────────────────
# 5. Alert Threshold Configuration
# ──────────────────────────────────────────────

ALERT_THRESHOLDS = {
    "psi": {
        "warning": 0.1,
        "critical": 0.25,
        "description": "Population Stability Index — distribution shift",
    },
    "ks_statistic": {
        "warning": 0.05,
        "critical": 0.1,
        "description": "Kolmogorov-Smirnov statistic — distribution difference",
    },
    "performance_decay": {
        "warning": 10.0,   # percentage
        "critical": 20.0,
        "description": "Performance metric degradation percentage",
    },
    "data_quality": {
        "warning": 0.05,  # null rate
        "critical": 0.10,
        "description": "Null rate threshold",
    },
}


def check_alert_threshold(metric_name: str, value: float) -> dict:
    """
    Check a value against configured alert thresholds.

    Parameters
    ----------
    metric_name : str
        Name of the metric.
    value : float
        Current value.

    Returns
    -------
    dict with level ('normal', 'warning', 'critical') and message.
    """
    thresholds = ALERT_THRESHOLDS.get(metric_name, {"warning": float("inf"), "critical": float("inf")})

    if value >= thresholds.get("critical", float("inf")):
        return {"level": "critical", "message": f"{metric_name} at critical level: {value:.4f}"}
    elif value >= thresholds.get("warning", float("inf")):
        return {"level": "warning", "message": f"{metric_name} at warning level: {value:.4f}"}

    return {"level": "normal", "message": f"{metric_name} within normal range: {value:.4f}"}


# ──────────────────────────────────────────────
# 6. Monitoring Dashboard
# ──────────────────────────────────────────────

class MonitoringDashboard:
    """
    Aggregate monitoring results into a unified dashboard.
    """

    def __init__(self, model_name: str):
        self.model_name = model_name
        self.feature_detector = FeatureDriftDetector()
        self.prediction_detector = PredictionDriftDetector()
        self.performance_tracker = PerformanceTracker(model_name)

    def generate_report(self) -> dict:
        """
        Generate a comprehensive monitoring report.

        Returns
        -------
        dict with drift metrics, performance trends, and alerts.
        """
        report = {
            "model_name": self.model_name,
            "timestamp": datetime.utcnow().isoformat(),
            "feature_drift": [],
            "prediction_drift": [],
            "performance_trend": {},
            "alerts": [],
            "health_status": "healthy",
        }

        # Performance trend
        report["performance_trend"] = self.performance_tracker.get_decay_trend()

        # Collect alerts
        if report["performance_trend"].get("alert"):
            report["alerts"].append("Performance decay detected")
            report["health_status"] = "degraded"

        return report

    def plot_history(self) -> str:
        """
        Generate a simple textual summary of monitoring history.

        Returns a formatted string for console display (notebooks should
        use matplotlib for proper visualizations).
        """
        recent = self.performance_tracker.get_recent_performance(10)
        if not recent:
            return "No monitoring data available."

        lines = [f"Performance History: {self.model_name}"]
        lines.append("-" * 50)
        for snap in recent:
            alert = " ⚠" if snap.alert_triggered else ""
            lines.append(
                f"  {snap.timestamp[:19]} | {snap.metric_name}: {snap.metric_value:.4f} "
                f"(drift: {snap.drift_percentage:+.1f}%){alert}",
            )
        return "\n".join(lines)
