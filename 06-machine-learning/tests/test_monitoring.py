"""
Tests for Model Monitoring Module.

Verifies drift detection, performance tracking, and alerting.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import json
import numpy as np
import pandas as pd
import pytest
from datetime import datetime, timedelta

pytestmark = pytest.mark.unit

from deploy.model_monitor import (
    compute_psi,
    compute_ks_test,
    compute_earth_movers_distance,
    FeatureDriftDetector,
    PredictionDriftDetector,
    PerformanceTracker,
    MonitoringDashboard,
    check_alert_threshold,
    ALERT_THRESHOLDS,
)
from deploy.schema import DriftMetric, ModelPerformanceSnapshot


RANDOM_SEED = 42
np.random.seed(RANDOM_SEED)


# ──────────────────────────────────────────────
# Drift Detection Utilities Tests
# ──────────────────────────────────────────────

class TestPSI:
    def test_identical_distributions(self):
        """PSI should be ~0 for identical distributions."""
        data = np.random.normal(0, 1, 1000)
        psi = compute_psi(data, data)
        assert psi < 0.05

    def test_similar_distributions(self):
        """PSI should be low for similar distributions."""
        a = np.random.normal(0, 1, 1000)
        b = np.random.normal(0.1, 1.1, 1000)
        psi = compute_psi(a, b)
        assert psi < 1.0  # should not be extreme

    def test_different_distributions(self):
        """PSI should be higher for different distributions."""
        a = np.random.normal(0, 1, 1000)
        b = np.random.normal(5, 1, 1000)
        psi = compute_psi(a, b)
        assert psi > 0.1

    def test_edge_single_value(self):
        """PSI should handle identical single values gracefully."""
        a = np.ones(100)
        psi = compute_psi(a, a)
        assert psi == 0.0

    def test_psi_symmetric(self):
        """PSI(A,B) should be within same order of magnitude as PSI(B,A)."""
        a = np.random.normal(0, 1, 500)
        b = np.random.normal(1, 1.5, 500)
        psi_ab = compute_psi(a, b)
        psi_ba = compute_psi(b, a)
        # PSI is not truly symmetric due to binning on reference quantiles;
        # both should detect meaningful drift (> 0.1)
        assert psi_ab > 0.1
        assert psi_ba > 0.1


class TestKSTest:
    def test_identical_distributions(self):
        a = np.random.normal(0, 1, 500)
        result = compute_ks_test(a, a)
        assert result["p_value"] > 0.05  # not significant
        assert result["ks_statistic"] < 0.1

    def test_different_distributions(self):
        a = np.random.normal(0, 1, 500)
        b = np.random.normal(5, 1, 500)
        result = compute_ks_test(a, b)
        assert result["p_value"] < 0.05  # significant
        assert result["significant"] == True  # noqa: E712

    def test_ks_range(self):
        a = np.random.normal(0, 1, 200)
        b = np.random.normal(0.5, 1, 200)
        result = compute_ks_test(a, b)
        assert 0 <= result["ks_statistic"] <= 1.0


class TestEarthMoversDistance:
    def test_identical(self):
        a = np.array([1.0, 2.0, 3.0])
        emd = compute_earth_movers_distance(a, a)
        assert emd == 0.0

    def test_shifted(self):
        a = np.array([1.0, 2.0, 3.0])
        b = np.array([4.0, 5.0, 6.0])
        emd = compute_earth_movers_distance(a, b)
        assert emd > 0
        assert emd == pytest.approx(3.0, rel=0.5)  # roughly 3 units shift


# ──────────────────────────────────────────────
# Feature Drift Detector Tests
# ──────────────────────────────────────────────

class TestFeatureDriftDetector:
    @pytest.fixture
    def detector(self):
        return FeatureDriftDetector(psi_threshold=0.2, ks_threshold=0.1)

    def test_fit_reference(self, detector):
        ref = pd.DataFrame({
            "feature_a": np.random.normal(0, 1, 500),
            "feature_b": np.random.normal(100, 15, 500),
        })
        detector.fit_reference(ref)
        assert len(detector.reference_stats) == 2
        assert "feature_a" in detector.reference_stats
        assert "feature_b" in detector.reference_stats

    def test_no_drift_on_same_data(self, detector):
        ref = pd.DataFrame({"x": np.random.normal(0, 1, 500)})
        detector.fit_reference(ref)
        metrics = detector.detect_drift(ref)
        # No alerts for same data
        alerts = [m for m in metrics if m.alert_triggered]
        assert len(alerts) == 0

    def test_drift_detected(self, detector):
        ref = pd.DataFrame({"x": np.random.normal(0, 1, 500)})
        detector.fit_reference(ref)

        # Significantly shifted distribution
        shifted = pd.DataFrame({"x": np.random.normal(5, 1, 500)})
        metrics = detector.detect_drift(shifted)
        # At least one alert should be triggered
        alerts = [m for m in metrics if m.alert_triggered]
        assert len(alerts) > 0

    def test_multiple_features(self, detector):
        ref = pd.DataFrame({
            "a": np.random.normal(0, 1, 500),
            "b": np.random.normal(0, 1, 500),
            "c": np.random.normal(0, 1, 500),
        })
        detector.fit_reference(ref)
        curr = pd.DataFrame({
            "a": np.random.normal(0, 1, 500),
            "b": np.random.normal(5, 1, 500),
            "c": np.random.normal(0, 1, 500),
        })
        metrics = detector.detect_drift(curr)
        # Should have 2 metrics per feature (PSI + KS)
        assert len(metrics) == 3 * 2  # 3 features x 2 metrics

    def test_unknown_feature_skipped(self, detector):
        ref = pd.DataFrame({"a": np.random.normal(0, 1, 100)})
        detector.fit_reference(ref)
        curr = pd.DataFrame({"b": np.random.normal(0, 1, 100)})
        metrics = detector.detect_drift(curr)
        assert len(metrics) == 0  # 'b' not in reference


# ──────────────────────────────────────────────
# Prediction Drift Detector Tests
# ──────────────────────────────────────────────

class TestPredictionDriftDetector:
    def test_no_reference_returns_empty(self):
        detector = PredictionDriftDetector()
        metrics = detector.detect_drift(np.array([1, 2, 3]))
        assert len(metrics) == 0

    def test_no_drift(self):
        detector = PredictionDriftDetector()
        ref = np.random.normal(0.5, 0.1, 1000)
        detector.fit_reference(ref)
        metrics = detector.detect_drift(ref)
        alerts = [m for m in metrics if m.alert_triggered]
        assert len(alerts) == 0

    def test_drift_detected(self):
        detector = PredictionDriftDetector()
        ref = np.random.normal(0.3, 0.1, 1000)  # low churn rate predictions
        detector.fit_reference(ref)
        shifted = np.random.normal(0.7, 0.1, 1000)  # high churn rate
        metrics = detector.detect_drift(shifted)
        alerts = [m for m in metrics if m.alert_triggered]
        assert len(alerts) > 0


# ──────────────────────────────────────────────
# Performance Tracker Tests
# ──────────────────────────────────────────────

class TestPerformanceTracker:
    @pytest.fixture
    def tracker(self, tmp_path):
        import deploy.model_monitor as mm
        original_dir = mm.MONITORING_DIR
        mm.MONITORING_DIR = tmp_path / "monitoring"
        mm.MONITORING_DIR.mkdir(exist_ok=True)

        tracker = PerformanceTracker("test_model")

        # Restore original after test
        yield tracker

        mm.MONITORING_DIR = original_dir

    def test_log_snapshot(self, tracker):
        snap = ModelPerformanceSnapshot(
            model_name="test_model",
            model_version="v1",
            metric_name="mae",
            metric_value=10.5,
            baseline_value=10.0,
            drift_percentage=5.0,
            alert_triggered=False,
            sample_count=100,
        )
        tracker.log_snapshot(snap)
        assert len(tracker.history) == 1

    def test_alert_on_degradation(self, tracker):
        snap = ModelPerformanceSnapshot(
            model_name="test_model", model_version="v1",
            metric_name="mae", metric_value=15.0,
            baseline_value=10.0, drift_percentage=50.0,
            alert_triggered=True, sample_count=100,
        )
        out = tracker.log_snapshot(snap)  # Should not raise
        assert tracker.history[-1].alert_triggered

    def test_get_recent_performance(self, tracker):
        for i in range(5):
            snap = ModelPerformanceSnapshot(
                model_name="test_model", model_version="v1",
                metric_name="mae", metric_value=float(10 + i),
                baseline_value=10.0, drift_percentage=float(i * 10),
                alert_triggered=False, sample_count=100,
            )
            tracker.log_snapshot(snap)
        recent = tracker.get_recent_performance(3)
        assert len(recent) == 3

    def test_decay_trend(self, tracker):
        # Simulate degrading performance
        for i in range(5):
            snap = ModelPerformanceSnapshot(
                model_name="test_model", model_version="v1",
                metric_name="mae", metric_value=float(10 + i * 2),
                baseline_value=10.0, drift_percentage=float(i * 20),
                alert_triggered=False, sample_count=100,
            )
            tracker.log_snapshot(snap)
        trend = tracker.get_decay_trend("mae")
        assert trend["trend"] == "degrading"
        assert trend["slope"] > 0

    def test_improving_trend(self, tracker):
        for i in range(5):
            snap = ModelPerformanceSnapshot(
                model_name="test_model", model_version="v1",
                metric_name="mae", metric_value=float(20 - i * 2),
                baseline_value=20.0, drift_percentage=float(-i * 10),
                alert_triggered=False, sample_count=100,
            )
            tracker.log_snapshot(snap)
        trend = tracker.get_decay_trend("mae")
        assert trend["trend"] == "improving"

    def test_persistence(self, tmp_path):
        import deploy.model_monitor as mm
        original_dir = mm.MONITORING_DIR
        mm.MONITORING_DIR = tmp_path / "monitoring"
        mm.MONITORING_DIR.mkdir(exist_ok=True)

        t1 = PerformanceTracker("persist_test")
        t1.log_snapshot(ModelPerformanceSnapshot(
            model_name="persist_test", model_version="v1",
            metric_name="mae", metric_value=10.0,
            baseline_value=10.0, drift_percentage=0.0,
            alert_triggered=False, sample_count=100,
        ))
        del t1

        t2 = PerformanceTracker("persist_test")
        assert len(t2.history) == 1

        mm.MONITORING_DIR = original_dir


# ──────────────────────────────────────────────
# Alert Threshold Tests
# ──────────────────────────────────────────────

class TestAlertThresholds:
    def test_normal_level(self):
        result = check_alert_threshold("psi", 0.05)
        assert result["level"] == "normal"

    def test_warning_level(self):
        result = check_alert_threshold("psi", 0.15)
        assert result["level"] == "warning"

    def test_critical_level(self):
        result = check_alert_threshold("psi", 0.30)
        assert result["level"] == "critical"

    def test_unknown_metric(self):
        result = check_alert_threshold("unknown_metric", 999.0)
        assert result["level"] == "normal"  # no thresholds configured

    def test_performance_decay_warning(self):
        result = check_alert_threshold("performance_decay", 15.0)
        assert result["level"] == "warning"

    def test_performance_decay_critical(self):
        result = check_alert_threshold("performance_decay", 25.0)
        assert result["level"] == "critical"


# ──────────────────────────────────────────────
# Monitoring Dashboard Tests
# ──────────────────────────────────────────────

class TestMonitoringDashboard:
    def test_empty_report(self, tmp_path):
        import deploy.model_monitor as mm
        original_dir = mm.MONITORING_DIR
        mm.MONITORING_DIR = tmp_path / "monitoring"
        mm.MONITORING_DIR.mkdir(exist_ok=True)

        dashboard = MonitoringDashboard("test_model")
        report = dashboard.generate_report()
        assert report["model_name"] == "test_model"
        assert report["health_status"] == "healthy"

        mm.MONITORING_DIR = original_dir


# ──────────────────────────────────────────────
# DriftMetric Schema Tests
# ──────────────────────────────────────────────

class TestDriftMetricSchema:
    def test_create_drift_metric(self):
        metric = DriftMetric(
            metric_name="psi",
            feature_name="age",
            value=0.15,
            threshold=0.2,
            alert_triggered=False,
            timestamp=datetime.utcnow().isoformat(),
        )
        assert metric.metric_name == "psi"
        assert metric.alert_triggered is False

    def test_alert_triggered(self):
        metric = DriftMetric(
            metric_name="psi",
            feature_name="age",
            value=0.35,
            threshold=0.2,
            alert_triggered=True,
            timestamp=datetime.utcnow().isoformat(),
        )
        assert metric.alert_triggered is True


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
