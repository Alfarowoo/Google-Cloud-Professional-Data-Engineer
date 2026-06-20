"""Tests for all attribution models — verifying mathematical correctness.

Each test validates that the model:
  1. Distributes credit according to its specified rule
  2. Sum of attributed values equals the conversion value
  3. Handles edge cases (empty, single, two touchpoints)
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

pytestmark = pytest.mark.unit

from attribution.attribution_models import (
    FirstClickModel,
    LastClickModel,
    LinearModel,
    PositionBasedModel,
    TimeDecayModel,
    get_attribution_summary,
    DEFAULT_MODELS,
)


# ---------------------------------------------------------------------------
# Tolerance helper (avoid pytest dependency for basic assertions)
# ---------------------------------------------------------------------------

def approx(expected: float, rel: float = 1e-6, abs_tol: float = 1e-12) -> "_Approx":
    return _Approx(expected, rel, abs_tol)


class _Approx:
    """Approximate comparison with relative/absolute tolerance."""

    def __init__(self, expected: float, rel: float, abs_tol: float):
        self.expected = expected
        self.rel = rel
        self.abs_tol = abs_tol

    def __eq__(self, actual: object) -> bool:
        if not isinstance(actual, (int, float)):
            return False
        diff = abs(actual - self.expected)
        tol = max(self.abs_tol, self.rel * max(abs(self.expected), abs(actual)))
        return diff <= tol

    def __repr__(self) -> str:
        return f"approx({self.expected}, rel={self.rel})"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _touchpoints(
    n: int = 3,
    start: datetime | None = None,
) -> list[dict[str, Any]]:
    """Create *n* test touchpoints with sequential timestamps."""
    if start is None:
        start = datetime(2026, 6, 1, 8, 0, 0)

    channels = ["Search", "Display", "Email", "Social", "Direct"]
    platforms = ["Google Ads", "Meta Ads", "LinkedIn Ads", "TikTok Ads"]

    return [
        {
            "platform": platforms[i % len(platforms)],
            "campaign": f"Campaign {chr(65 + i)}",
            "channel": channels[i % len(channels)],
            "timestamp": start + timedelta(hours=i * 24),
            "cost": 5.0 + i * 2.0,
        }
        for i in range(n)
    ]


# ---------------------------------------------------------------------------
# Last Click
# ---------------------------------------------------------------------------

def test_last_click_all_to_last() -> None:
    model = LastClickModel()
    result = model.attribute(_touchpoints(4), 1000.0)
    assert len(result) == 1, "Should attribute to exactly one touchpoint"
    assert result[3] == approx(1000.0), f"Expected 1000 at index 3, got {result}"
    print("  PASSED  test_last_click_all_to_last")


def test_last_click_single() -> None:
    model = LastClickModel()
    result = model.attribute(_touchpoints(1), 500.0)
    assert result[0] == 500.0
    print("  PASSED  test_last_click_single")


def test_last_click_empty() -> None:
    model = LastClickModel()
    assert model.attribute([], 1000.0) == {}
    print("  PASSED  test_last_click_empty")


# ---------------------------------------------------------------------------
# First Click
# ---------------------------------------------------------------------------

def test_first_click_all_to_first() -> None:
    model = FirstClickModel()
    result = model.attribute(_touchpoints(4), 1000.0)
    assert len(result) == 1
    assert result[0] == 1000.0
    print("  PASSED  test_first_click_all_to_first")


def test_first_click_empty() -> None:
    model = FirstClickModel()
    assert model.attribute([], 500.0) == {}
    print("  PASSED  test_first_click_empty")


# ---------------------------------------------------------------------------
# Linear
# ---------------------------------------------------------------------------

def test_linear_equal_distribution() -> None:
    model = LinearModel()
    result = model.attribute(_touchpoints(4), 1000.0)
    assert len(result) == 4
    for i in range(4):
        assert result[i] == 250.0, f"Index {i}: expected 250.0, got {result[i]}"
    print("  PASSED  test_linear_equal_distribution")


def test_linear_sum() -> None:
    model = LinearModel()
    result = model.attribute(_touchpoints(5), 1000.0)
    assert sum(result.values()) == approx(1000.0)
    print("  PASSED  test_linear_sum")


def test_linear_single() -> None:
    model = LinearModel()
    result = model.attribute(_touchpoints(1), 500.0)
    assert result[0] == 500.0
    print("  PASSED  test_linear_single")


# ---------------------------------------------------------------------------
# Time Decay
# ---------------------------------------------------------------------------

def test_time_decay_more_weight_to_recent() -> None:
    model = TimeDecayModel(decay_rate=0.5)
    result = model.attribute(_touchpoints(5), 1000.0)
    for i in range(1, 5):
        assert result[i] > result[i - 1], (
            f"Touchpoint {i} ({result[i]:.2f}) should have more credit "
            f"than {i - 1} ({result[i - 1]:.2f})"
        )
    print("  PASSED  test_time_decay_more_weight_to_recent")


def test_time_decay_sum() -> None:
    model = TimeDecayModel(decay_rate=0.1)
    result = model.attribute(_touchpoints(4), 1000.0)
    assert sum(result.values()) == approx(1000.0)
    print("  PASSED  test_time_decay_sum")


def test_time_decay_half_life() -> None:
    """After 1 half-life, the earlier touchpoint should have half the weight."""
    model = TimeDecayModel(half_life_days=1.0)
    tps = _touchpoints(2, datetime(2026, 6, 1))
    tps[1]["timestamp"] = tps[0]["timestamp"] + timedelta(days=1)
    result = model.attribute(tps, 100.0)
    # weight(t=1d) = e^(-ln2) = 0.5, weight(t=0) = 1.0
    # last credit = 100 * 1.0 / (1.0 + 0.5) = 66.66
    # first credit = 100 * 0.5 / (1.5) = 33.33
    assert result[1] == approx(66.6667, rel=0.01), f"Expected ~66.67, got {result[1]}"
    assert result[0] == approx(33.3333, rel=0.01), f"Expected ~33.33, got {result[0]}"
    print("  PASSED  test_time_decay_half_life")


def test_time_decay_zero_rate() -> None:
    """Zero decay rate = equal weights = linear."""
    model = TimeDecayModel(decay_rate=0.0)
    result = model.attribute(_touchpoints(4), 1000.0)
    for v in result.values():
        assert v == approx(250.0)
    print("  PASSED  test_time_decay_zero_rate")


# ---------------------------------------------------------------------------
# Position Based
# ---------------------------------------------------------------------------

def test_position_based_40_20_40() -> None:
    model = PositionBasedModel()
    tps = _touchpoints(5)
    result = model.attribute(tps, 1000.0)
    assert result[0] == approx(400.0), f"First expected 400, got {result[0]}"
    assert result[4] == approx(400.0), f"Last expected 400, got {result[4]}"
    for i in range(1, 4):
        assert result[i] == approx(66.6667, rel=0.01), f"Middle {i}: expected ~66.67"
    assert sum(result.values()) == approx(1000.0)
    print("  PASSED  test_position_based_40_20_40")


def test_position_based_two_touches() -> None:
    model = PositionBasedModel()
    result = model.attribute(_touchpoints(2), 1000.0)
    assert result[0] == 500.0
    assert result[1] == 500.0
    print("  PASSED  test_position_based_two_touches")


def test_position_based_single() -> None:
    model = PositionBasedModel()
    result = model.attribute(_touchpoints(1), 1000.0)
    assert result[0] == 1000.0
    print("  PASSED  test_position_based_single")


def test_position_based_custom_weights() -> None:
    """Custom weights 30/10/60 should work correctly."""
    model = PositionBasedModel(first_weight=0.3, last_weight=0.6)
    result = model.attribute(_touchpoints(4), 1000.0)
    # first = 300, last = 600, middle = 100 / 2 = 50
    assert result[0] == approx(300.0)
    assert result[3] == approx(600.0)
    # Middle values may have floating-point drift: 1.0 - 0.3 - 0.6 = 0.09999998
    assert result[1] == approx(50.0, rel=1e-4)
    assert result[2] == approx(50.0, rel=1e-4)
    assert sum(result.values()) == approx(1000.0)
    print("  PASSED  test_position_based_custom_weights")


# ---------------------------------------------------------------------------
# Cross-model guarantees
# ---------------------------------------------------------------------------

def test_all_models_sum_matches() -> None:
    """Every model must distribute 100% of the conversion value."""
    tps = _touchpoints(4)
    for name, model in DEFAULT_MODELS.items():
        result = model.attribute(tps, 1000.0)
        total = sum(result.values())
        assert total == approx(1000.0), (
            f"{model.name}: sum {total:.4f} != 1000.0"
        )
    print("  PASSED  test_all_models_sum_matches")


def test_all_models_handle_empty() -> None:
    """Every model must handle empty touchpoints gracefully."""
    for name, model in DEFAULT_MODELS.items():
        assert model.attribute([], 1000.0) == {}, f"{model.name} failed on empty"
    print("  PASSED  test_all_models_handle_empty")


def test_all_models_single() -> None:
    """Every model must give 100% credit to a single touchpoint."""
    for name, model in DEFAULT_MODELS.items():
        result = model.attribute(_touchpoints(1), 500.0)
        assert result[0] == 500.0, f"{model.name}: expected 500, got {result[0]}"
    print("  PASSED  test_all_models_single")


# ---------------------------------------------------------------------------
# get_attribution_summary
# ---------------------------------------------------------------------------

def test_get_attribution_summary() -> None:
    tps = _touchpoints(4)
    summary = get_attribution_summary(tps, 1000.0)

    assert "Last Click" in summary
    assert "Linear" in summary
    assert "Position Based" in summary

    # Every channel-share sum should be ~1000
    for model_name, channels in summary.items():
        assert sum(channels.values()) == approx(1000.0), (
            f"{model_name}: channel sum {sum(channels.values())} != 1000"
        )

    print("  PASSED  test_get_attribution_summary")


# ---------------------------------------------------------------------------
# Run-all
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Run all tests in sequence
    tests = [
        test_last_click_all_to_last,
        test_last_click_single,
        test_last_click_empty,
        test_first_click_all_to_first,
        test_first_click_empty,
        test_linear_equal_distribution,
        test_linear_sum,
        test_linear_single,
        test_time_decay_more_weight_to_recent,
        test_time_decay_sum,
        test_time_decay_half_life,
        test_time_decay_zero_rate,
        test_position_based_40_20_40,
        test_position_based_two_touches,
        test_position_based_single,
        test_position_based_custom_weights,
        test_all_models_sum_matches,
        test_all_models_handle_empty,
        test_all_models_single,
        test_get_attribution_summary,
    ]
    failures = 0
    for t in tests:
        try:
            t()
        except Exception as e:
            print(f"  FAILED  {t.__name__}: {e}")
            failures += 1
    print(f"\n{'=' * 50}")
    if failures:
        print(f"  {failures} / {len(tests)} tests FAILED")
    else:
        print(f"  All {len(tests)} tests PASSED")
    print(f"{'=' * 50}")
