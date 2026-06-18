"""Simulate realistic multi-touch customer journeys for marketing analytics.

Generates journeys with configurable parameters, simulating real marketing
funnel behavior with multi-platform touch sequences across 5 ad platforms.
Each journey represents a customer's path from first interaction to conversion.
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

# ---------------------------------------------------------------------------
# Platform & campaign configuration
# ---------------------------------------------------------------------------

PLATFORMS: dict[str, dict[str, Any]] = {
    "Google Ads": {
        "channels": ["Search", "Display", "YouTube", "Shopping", "Discovery"],
        "cost_per_interaction": (0.5, 5.0),
    },
    "Meta Ads": {
        "channels": ["Feed", "Stories", "Reels", "Messenger", "Audience Network"],
        "cost_per_interaction": (0.3, 3.0),
    },
    "LinkedIn Ads": {
        "channels": ["Sponsored Content", "InMail", "Text Ads", "Dynamic Ads", "Video Ads"],
        "cost_per_interaction": (2.0, 12.0),
    },
    "TikTok Ads": {
        "channels": ["In-Feed", "Brand Takeover", "Hashtag Challenge", "Branded Effect", "Spark Ads"],
        "cost_per_interaction": (0.2, 2.5),
    },
}

CAMPAIGN_TEMPLATES: list[dict[str, Any]] = [
    {"name": "Brand Awareness Q{quarter}",                "type": "Awareness",     "budget_range": (10000, 50000)},
    {"name": "Product Launch {product}",                  "type": "Consideration", "budget_range": (20000, 80000)},
    {"name": "Retargeting {segment}",                     "type": "Conversion",    "budget_range": (5000, 20000)},
    {"name": "Seasonal Promo {season}",                   "type": "Conversion",    "budget_range": (15000, 60000)},
    {"name": "Content Marketing {theme}",                 "type": "Awareness",     "budget_range": (5000, 15000)},
    {"name": "Lead Gen {vertical}",                       "type": "Consideration", "budget_range": (10000, 30000)},
    {"name": "Retention {tier}",                          "type": "Retention",     "budget_range": (3000, 10000)},
    {"name": "Webinar {topic}",                          "type": "Consideration", "budget_range": (5000, 20000)},
    {"name": "Competitive Conquest {competitor}",         "type": "Awareness",     "budget_range": (10000, 25000)},
    {"name": "Holiday {holiday}",                        "type": "Conversion",    "budget_range": (20000, 100000)},
]

SEGMENTS    = ["Enterprise", "SMB", "Mid-Market", "Startup"]
PRODUCTS    = ["Analytics Pro", "Data Suite", "Marketing Cloud", "Insights Platform"]
SEASONS     = ["Summer", "Fall", "Winter", "Spring"]
THEMES      = ["Thought Leadership", "Case Studies", "Industry Reports", "Best Practices"]
VERTICALS   = ["Healthcare", "Finance", "Retail", "Technology", "Manufacturing"]
TIERS       = ["Gold", "Silver", "Bronze"]
TOPICS      = ["Data Strategy", "Digital Transformation", "Customer Intelligence"]
COMPETITORS = ["Competitor A", "Competitor B", "Competitor C"]
HOLIDAYS    = ["Christmas", "Black Friday", "New Year", "Summer Sale"]
QUARTERS    = ["Q1", "Q2", "Q3", "Q4"]

# ---------------------------------------------------------------------------
# Core data classes
# ---------------------------------------------------------------------------


@dataclass
class Campaign:
    """A marketing campaign with budget, duration, and targeting."""

    id: str
    name: str
    platform: str
    type: str
    budget: float
    start_date: datetime
    end_date: datetime
    target_audience: str

    def duration_days(self) -> int:
        return max(1, (self.end_date - self.start_date).days)


@dataclass
class Touchpoint:
    """A single interaction in a customer journey."""

    platform: str
    campaign: str
    campaign_id: str
    channel: str
    timestamp: datetime
    cost: float
    interaction_type: str = "click"


@dataclass
class CustomerJourney:
    """A customer's complete journey from first touch to conversion."""

    journey_id: str
    customer_id: str
    touchpoints: list[Touchpoint] = field(default_factory=list)
    conversion_value: float = 0.0
    converted: bool = False
    final_channel: str = ""

    def total_cost(self) -> float:
        return sum(tp.cost for tp in self.touchpoints)

    def touchpoint_count(self) -> int:
        return len(self.touchpoints)

    def platforms_used(self) -> set[str]:
        return {tp.platform for tp in self.touchpoints}

    def path_length_days(self) -> float:
        if len(self.touchpoints) < 2:
            return 0.0
        return (self.touchpoints[-1].timestamp - self.touchpoints[0].timestamp).total_seconds() / 86400.0


# ---------------------------------------------------------------------------
# Journey simulator
# ---------------------------------------------------------------------------


class JourneySimulator:
    """Generate realistic multi-touch customer journeys.

    Creates campaigns across all platforms, then generates journeys
    with realistic touch patterns, conversion rates, and values.

    Args:
        seed: Random seed for reproducible results.
        lookback_days: How many days of history to simulate.
    """

    def __init__(self, seed: int = 42, lookback_days: int = 30):
        self.random = random.Random(seed)
        self.lookback_days = lookback_days
        self._campaigns: list[Campaign] = []
        self._generate_campaigns()

    # ------------------------------------------------------------------
    # Campaign generation
    # ------------------------------------------------------------------

    def _generate_campaigns(self) -> None:
        """Generate a realistic set of campaigns across all platforms."""
        campaign_id = 0
        now = datetime(2026, 6, 1)

        for platform in PLATFORMS:
            for _ in range(4):  # 4 campaigns per platform
                template = self.random.choice(CAMPAIGN_TEMPLATES)
                name = template["name"].format(
                    quarter=self.random.choice(QUARTERS),
                    product=self.random.choice(PRODUCTS),
                    segment=self.random.choice(SEGMENTS),
                    season=self.random.choice(SEASONS),
                    theme=self.random.choice(THEMES),
                    vertical=self.random.choice(VERTICALS),
                    tier=self.random.choice(TIERS),
                    topic=self.random.choice(TOPICS),
                    competitor=self.random.choice(COMPETITORS),
                    holiday=self.random.choice(HOLIDAYS),
                )
                budget_min, budget_max = template["budget_range"]
                budget = self.random.uniform(budget_min, budget_max)
                start_offset = self.random.randint(10, 120)
                duration = self.random.randint(14, 60)

                campaign = Campaign(
                    id=f"CAMP-{platform[:2].upper()}-{campaign_id:04d}",
                    name=name,
                    platform=platform,
                    type=template["type"],
                    budget=round(budget, 2),
                    start_date=now - timedelta(days=start_offset),
                    end_date=now - timedelta(days=start_offset - duration),
                    target_audience=self.random.choice(SEGMENTS),
                )
                self._campaigns.append(campaign)
                campaign_id += 1

    @property
    def campaigns(self) -> list[Campaign]:
        return list(self._campaigns)

    # ------------------------------------------------------------------
    # Touchpoint generation
    # ------------------------------------------------------------------

    def _pick_active_campaign(self, at_time: datetime) -> Campaign | None:
        """Pick a random campaign active at the given time."""
        active = [c for c in self._campaigns if c.start_date <= at_time <= c.end_date]
        return self.random.choice(active) if active else None

    def _generate_touchpoints(
        self, start_date: datetime, conversion_date: datetime
    ) -> list[Touchpoint]:
        """Generate a realistic sequence of touchpoints for a journey."""
        touchpoints: list[Touchpoint] = []
        current = start_date

        # Number of touchpoints: 1-12, skewed toward fewer (geometric-like)
        n_touches = int(min(12, max(1, self.random.expovariate(0.3) + 1)))

        for _ in range(n_touches):
            platform = self.random.choice(list(PLATFORMS.keys()))
            channels = PLATFORMS[platform]["channels"]
            channel = self.random.choice(channels)

            cost_min, cost_max = PLATFORMS[platform]["cost_per_interaction"]
            cost = round(self.random.uniform(cost_min, cost_max), 4)

            campaign = self._pick_active_campaign(current)
            campaign_name = campaign.name if campaign else "Unknown"
            campaign_id = campaign.id if campaign else "UNKNOWN"

            touchpoints.append(Touchpoint(
                platform=platform,
                campaign=campaign_name,
                campaign_id=campaign_id,
                channel=channel,
                timestamp=current,
                cost=cost,
            ))

            # Gap between touchpoints: 6 hours to 5 days
            gap_hours = self.random.uniform(6, 120)
            current += timedelta(hours=gap_hours)
            if current > conversion_date:
                break

        return touchpoints

    # ------------------------------------------------------------------
    # Journey generation
    # ------------------------------------------------------------------

    def generate_journeys(self, n: int = 1000) -> list[CustomerJourney]:
        """Generate *n* simulated customer journeys.

        Each journey has a realistic number of touchpoints across
        multiple platforms. Approximately 70% of journeys convert
        with conversion values following a log-normal distribution.
        """
        now = datetime(2026, 6, 1)
        journeys: list[CustomerJourney] = []

        for i in range(n):
            customer_id = f"CUST-{i:06d}"
            journey_id = hashlib.md5(
                f"{customer_id}-{self.random.random()}".encode()
            ).hexdigest()[:12]

            # Journey starts anywhere in the lookback window
            journey_start = now - timedelta(
                days=self.random.randint(1, self.lookback_days)
            )
            conversion_date = min(
                journey_start + timedelta(days=self.random.randint(1, 14)),
                now,
            )

            touchpoints = self._generate_touchpoints(journey_start, conversion_date)

            # ~70% of journeys result in a conversion
            converted = self.random.random() < 0.70
            conversion_value = 0.0
            final_channel = ""

            if converted and touchpoints:
                conversion_value = round(
                    self.random.lognormvariate(math.log(300), 0.8), 2
                )
                final_channel = touchpoints[-1].channel

            journeys.append(CustomerJourney(
                journey_id=journey_id,
                customer_id=customer_id,
                touchpoints=touchpoints,
                conversion_value=conversion_value,
                converted=converted,
                final_channel=final_channel,
            ))

        return journeys
