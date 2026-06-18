"""Multi-touch attribution pipeline for marketing analytics.

Processes customer journeys through multiple attribution models
and produces channel-level, campaign-level, and platform-level reports.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Ensure project root is importable
_root = str(Path(__file__).resolve().parent.parent)
if _root not in sys.path:
    sys.path.insert(0, _root)

from attribution.attribution_models import (
    AttributionModel,
    FirstClickModel,
    LastClickModel,
    LinearModel,
    PositionBasedModel,
    TimeDecayModel,
    DEFAULT_MODELS,
)


@dataclass
class AttributionResult:
    """Aggregated results of applying an attribution model to a set of journeys."""

    model_name: str
    total_conversion_value: float
    by_channel: dict[str, float] = field(default_factory=dict)
    by_platform: dict[str, float] = field(default_factory=dict)
    by_campaign: dict[str, float] = field(default_factory=dict)
    channel_shares: dict[str, float] = field(default_factory=dict)
    platform_shares: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        total = self.total_conversion_value or 1.0
        self.channel_shares = {k: v / total for k, v in self.by_channel.items()}
        self.platform_shares = {k: v / total for k, v in self.by_platform.items()}


class AttributionPipeline:
    """Pipeline that runs multiple attribution models across customer journeys.

    Args:
        models: List of AttributionModel instances. Defaults to all standard models.
    """

    def __init__(self, models: list[AttributionModel] | None = None):
        self.models = models or list(DEFAULT_MODELS.values())

    def run(
        self,
        journeys: list[Any],
        conversion_value_attr: str = "conversion_value",
        touchpoints_attr: str = "touchpoints",
    ) -> dict[str, AttributionResult]:
        """Run all attribution models on the given journeys.

        Args:
            journeys: List of journey objects (dict or dataclass) with
                      touchpoints and conversion_value.
            conversion_value_attr: Attribute name for conversion value.
            touchpoints_attr: Attribute name for touchpoints list.

        Returns:
            Dict mapping model name -> AttributionResult.
        """
        results: dict[str, AttributionResult] = {}

        for model in self.models:
            by_channel: dict[str, float] = defaultdict(float)
            by_platform: dict[str, float] = defaultdict(float)
            by_campaign: dict[str, float] = defaultdict(float)
            total_value = 0.0

            for journey in journeys:
                touchpoints = _get_attr(journey, touchpoints_attr)
                conv_value = _get_attr(journey, conversion_value_attr)

                if not touchpoints or conv_value <= 0:
                    continue

                # Normalise touchpoints to dicts
                tp_dicts = [_as_dict(tp) for tp in touchpoints]
                attribution = model.attribute(tp_dicts, conv_value)

                for idx, value in attribution.items():
                    tp = tp_dicts[idx]
                    by_channel[tp["channel"]] += value
                    by_platform[tp["platform"]] += value
                    by_campaign[tp["campaign"]] += value

                total_value += conv_value

            results[model.name] = AttributionResult(
                model_name=model.name,
                total_conversion_value=total_value,
                by_channel=dict(by_channel),
                by_platform=dict(by_platform),
                by_campaign=dict(by_campaign),
            )

        return results

    def compare_models(
        self,
        results: dict[str, AttributionResult],
    ) -> list[dict[str, Any]]:
        """Generate a comparison table across model results.

        Args:
            results: Dict from ``run()`` mapping model name to AttributionResult.

        Returns:
            List of dicts with keys: model, channel, attributed_value, share.
        """
        comparison: list[dict[str, Any]] = []
        for model_name, result in results.items():
            for channel, value in sorted(
                result.by_channel.items(), key=lambda x: x[1], reverse=True
            ):
                comparison.append({
                    "model": model_name,
                    "channel": channel,
                    "attributed_value": round(value, 2),
                    "share": round(result.channel_shares.get(channel, 0), 4),
                })
        return comparison


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_attr(obj: Any, attr: str) -> Any:
    """Get an attribute from either a dict or an object."""
    return obj[attr] if isinstance(obj, dict) else getattr(obj, attr)


def _as_dict(tp: Any) -> dict[str, Any]:
    """Convert a touchpoint to a dict (if not already)."""
    if isinstance(tp, dict):
        return tp
    return {
        "platform": tp.platform,
        "campaign": tp.campaign,
        "campaign_id": tp.campaign_id,
        "channel": tp.channel,
        "timestamp": tp.timestamp,
        "cost": tp.cost,
    }


# ---------------------------------------------------------------------------
# Convenience
# ---------------------------------------------------------------------------


def run_attribution_pipeline(
    journeys: list[Any],
    models: list[str] | None = None,
) -> dict[str, AttributionResult]:
    """Convenience function to run the attribution pipeline.

    Args:
        journeys: List of CustomerJourney objects (or dicts).
        models: List of model keys to use (e.g. ``["last_click", "linear"]``).
                Defaults to all standard models.

    Returns:
        Dict of model name -> AttributionResult.
    """
    model_map: dict[str, AttributionModel] = {
        "last_click": LastClickModel(),
        "first_click": FirstClickModel(),
        "linear": LinearModel(),
        "time_decay": TimeDecayModel(),
        "position_based": PositionBasedModel(),
    }

    selected = [model_map[m] for m in models if m in model_map] if models else list(model_map.values())
    pipeline = AttributionPipeline(models=selected)
    return pipeline.run(journeys)
