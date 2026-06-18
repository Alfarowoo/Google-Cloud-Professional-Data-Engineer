"""Pure implementations of multi-touch attribution models.

Each model takes a list of touchpoints (ordered by time) and a conversion_value,
and returns a dictionary mapping each touchpoint index to its attributed value.

Industry-standard models:
  - Last Click:    100% to final touchpoint
  - First Click:   100% to first touchpoint
  - Linear:        Equal credit across all touchpoints
  - Time Decay:    Exponential weight by recency
  - Position Based: 40% first, 20% middle, 40% last
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any


class AttributionModel:
    """Base class for attribution models."""

    def __init__(self, name: str):
        self.name = name

    def attribute(
        self, touchpoints: list[dict[str, Any]], conversion_value: float
    ) -> dict[int, float]:
        """Attribute the conversion value across touchpoints.

        Args:
            touchpoints: List of touchpoints ordered by time (oldest first).
            conversion_value: Total monetary value of the conversion.

        Returns:
            Dict mapping touchpoint index (in the input list) to attributed value.
        """
        raise NotImplementedError

    def describe(self) -> str:
        """Return a human-readable description of this model."""
        raise NotImplementedError


class LastClickModel(AttributionModel):
    """Last Click Attribution — 100% credit to the last touchpoint.

    The most common model in digital advertising. Simple and easy to implement
    but heavily biases toward bottom-of-funnel channels.
    """

    def __init__(self):
        super().__init__("Last Click")

    def attribute(
        self, touchpoints: list[dict[str, Any]], conversion_value: float
    ) -> dict[int, float]:
        if not touchpoints:
            return {}
        return {len(touchpoints) - 1: conversion_value}

    def describe(self) -> str:
        return (
            "Last Click Attribution: Assigns 100% of conversion credit "
            "to the final touchpoint before conversion. Simple but biases "
            "toward bottom-of-funnel channels."
        )


class FirstClickModel(AttributionModel):
    """First Click Attribution — 100% credit to the first touchpoint.

    Highlights top-of-funnel awareness channels. Useful for understanding
    which channels drive initial discovery but ignores nurturing efforts.
    """

    def __init__(self):
        super().__init__("First Click")

    def attribute(
        self, touchpoints: list[dict[str, Any]], conversion_value: float
    ) -> dict[int, float]:
        if not touchpoints:
            return {}
        return {0: conversion_value}

    def describe(self) -> str:
        return (
            "First Click Attribution: Assigns 100% of conversion credit "
            "to the first touchpoint. Highlights top-of-funnel awareness "
            "channels but ignores nurturing efforts."
        )


class LinearModel(AttributionModel):
    """Linear Attribution — Equal credit across all touchpoints.

    Most democratic model. Every touchpoint gets the same credit regardless
    of position. Useful for content-heavy funnels where each interaction
    plays a role in moving the customer forward.
    """

    def __init__(self):
        super().__init__("Linear")

    def attribute(
        self, touchpoints: list[dict[str, Any]], conversion_value: float
    ) -> dict[int, float]:
        if not touchpoints:
            return {}
        share = conversion_value / len(touchpoints)
        return {i: share for i in range(len(touchpoints))}

    def describe(self) -> str:
        return (
            "Linear Attribution: Distributes credit equally across all "
            "touchpoints. Fair for content-heavy funnels where every "
            "interaction matters, but may overvalue minor touches."
        )


class TimeDecayModel(AttributionModel):
    """Time Decay Attribution — More credit to recent touchpoints.

    Uses exponential decay: weight = e^(-lambda * days_since_touch)

    The decay_rate (lambda) controls how quickly older touches lose value.
    Higher lambda = steeper decay. The half_life_days parameter provides
    a more intuitive alternative: after N days, a touchpoint's weight is
    halved.

    Default: lambda = 0.1, which means a touchpoint 7 days ago has ~50%
    of the weight of a touchpoint today.
    """

    def __init__(self, decay_rate: float = 0.1, half_life_days: float | None = None):
        super().__init__("Time Decay")
        if half_life_days is not None:
            # lambda = ln(2) / half_life
            self.decay_rate = math.log(2) / half_life_days
        else:
            self.decay_rate = decay_rate

    def attribute(
        self, touchpoints: list[dict[str, Any]], conversion_value: float
    ) -> dict[int, float]:
        if not touchpoints:
            return {}

        # Use the last touchpoint's timestamp as the conversion time
        conversion_time = touchpoints[-1]["timestamp"]

        # Calculate exponential decay weights
        weights = []
        for tp in touchpoints:
            days_ago = (conversion_time - tp["timestamp"]).total_seconds() / 86400.0
            weight = math.exp(-self.decay_rate * max(0.0, days_ago))
            weights.append(weight)

        total_weight = sum(weights)
        if total_weight == 0:
            return {i: 0.0 for i in range(len(touchpoints))}

        return {
            i: (weight / total_weight) * conversion_value
            for i, weight in enumerate(weights)
        }

    def describe(self) -> str:
        return (
            f"Time Decay Attribution (lambda={self.decay_rate:.3f}): "
            f"Exponentially decaying weight based on recency. "
            f"Half-life: {math.log(2) / self.decay_rate:.1f} days."
        )


class PositionBasedModel(AttributionModel):
    """Position Based (U-Shaped) Attribution — 40/20/40 split.

    The most popular multi-touch model. Gives 40% credit to the first
    touchpoint (acquisition), 40% to the last touchpoint (conversion),
    and distributes the remaining 20% equally among middle interactions.

    Credits can be customized via first_weight and last_weight parameters.
    """

    def __init__(self, first_weight: float = 0.4, last_weight: float = 0.4):
        super().__init__("Position Based")
        self.first_weight = first_weight
        self.last_weight = last_weight

    def attribute(
        self, touchpoints: list[dict[str, Any]], conversion_value: float
    ) -> dict[int, float]:
        n = len(touchpoints)
        if n == 0:
            return {}
        if n == 1:
            return {0: conversion_value}
        if n == 2:
            return {0: conversion_value * 0.5, 1: conversion_value * 0.5}

        middle_weight = 1.0 - self.first_weight - self.last_weight
        middle_share = (middle_weight * conversion_value) / (n - 2)

        result: dict[int, float] = {}
        for i in range(n):
            if i == 0:
                result[i] = self.first_weight * conversion_value
            elif i == n - 1:
                result[i] = self.last_weight * conversion_value
            else:
                result[i] = middle_share
        return result

    def describe(self) -> str:
        return (
            f"Position Based Attribution ({self.first_weight:.0%}/"
            f"{1.0 - self.first_weight - self.last_weight:.0%}/"
            f"{self.last_weight:.0%}): "
            f"Emphasizes first (acquisition) and last (conversion) touches, "
            f"with remaining credit spread across middle interactions."
        )


# Registry of available model classes
AVAILABLE_MODELS: dict[str, type[AttributionModel]] = {
    "last_click": LastClickModel,
    "first_click": FirstClickModel,
    "linear": LinearModel,
    "time_decay": TimeDecayModel,
    "position_based": PositionBasedModel,
}

# Default model instances with standard parameters
DEFAULT_MODELS: dict[str, AttributionModel] = {
    "last_click": LastClickModel(),
    "first_click": FirstClickModel(),
    "linear": LinearModel(),
    "time_decay": TimeDecayModel(decay_rate=0.1),
    "position_based": PositionBasedModel(),
}


def get_attribution_summary(
    touchpoints: list[dict[str, Any]],
    conversion_value: float,
    models: list[AttributionModel] | None = None,
) -> dict[str, dict[str, float]]:
    """Run multiple attribution models and return a channel-level summary.

    Args:
        touchpoints: List of touchpoint dicts ordered by time (oldest first).
        conversion_value: Total conversion value to attribute.
        models: List of models to run. Defaults to all standard models.

    Returns:
        Dict mapping model name -> {channel: attributed_value}
    """
    if models is None:
        models = list(DEFAULT_MODELS.values())

    result: dict[str, dict[str, float]] = {}
    for model in models:
        attr = model.attribute(touchpoints, conversion_value)

        # Aggregate by channel
        by_channel: dict[str, float] = {}
        for idx, value in attr.items():
            channel = touchpoints[idx].get("channel", "unknown")
            by_channel[channel] = by_channel.get(channel, 0.0) + value

        result[model.name] = by_channel

    return result
