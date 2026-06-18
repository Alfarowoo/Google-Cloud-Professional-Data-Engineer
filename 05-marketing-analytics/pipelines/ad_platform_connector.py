"""Abstract connector for ad platform data with simulated implementations.

Provides a common interface for fetching campaign configurations and
performance data from Google Ads, Meta Ads, LinkedIn Ads, and TikTok Ads.
All data is simulated locally — no API keys required.

Each connector generates realistic metrics based on platform-specific
baselines (CTR, CPC, CVR, AOV) with daily variation.
"""

from __future__ import annotations

import abc
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any


@dataclass
class AdPerformanceRecord:
    """A single day's performance data for one campaign/platform combination."""

    date: datetime
    campaign_id: str
    campaign_name: str
    platform: str
    impressions: int
    clicks: int
    spend: float
    conversions: int
    revenue: float

    @property
    def ctr(self) -> float:
        """Click-through rate = clicks / impressions."""
        if self.impressions == 0:
            return 0.0
        return self.clicks / self.impressions

    @property
    def cpc(self) -> float:
        """Cost per click = spend / clicks."""
        if self.clicks == 0:
            return 0.0
        return self.spend / self.clicks

    @property
    def cpa(self) -> float:
        """Cost per acquisition = spend / conversions."""
        if self.conversions == 0:
            return 0.0
        return self.spend / self.conversions

    @property
    def roas(self) -> float:
        """Return on ad spend = revenue / spend."""
        if self.spend == 0:
            return 0.0
        return self.revenue / self.spend


@dataclass
class CampaignConfig:
    """Configuration for a simulated campaign."""

    id: str
    name: str
    platform: str
    type: str
    budget: float
    start_date: datetime
    end_date: datetime
    target_audience: str
    daily_budget: float = 0.0

    def __post_init__(self) -> None:
        if self.daily_budget == 0.0:
            days = max(1, (self.end_date - self.start_date).days)
            self.daily_budget = round(self.budget / days, 2)


# ---------------------------------------------------------------------------
# Abstract base connector
# ---------------------------------------------------------------------------


class AdPlatformConnector(abc.ABC):
    """Abstract base class for ad platform connectors.

    Each platform connector implements:
      - fetch_campaigns():     Return list of active campaign configs
      - fetch_performance():   Return daily performance records for a campaign
      - _get_platform_config(): Platform-specific performance baselines
    """

    def __init__(self, platform_name: str, seed: int = 42):
        self.platform_name = platform_name
        self.random = random.Random(hash(f"{platform_name}-{seed}"))

    @abc.abstractmethod
    def fetch_campaigns(self) -> list[CampaignConfig]:
        """Fetch campaign configurations from the platform."""
        ...

    @abc.abstractmethod
    def fetch_performance(
        self,
        campaign: CampaignConfig,
        start_date: datetime,
        end_date: datetime,
    ) -> list[AdPerformanceRecord]:
        """Fetch daily performance data for a campaign within a date range."""
        ...

    def _generate_daily_performance(
        self,
        campaign: CampaignConfig,
        date: datetime,
        base_impressions: int,
    ) -> AdPerformanceRecord:
        """Generate realistic daily performance for a campaign.

        Uses the platform's typical CTR, CPC, CVR, and AOV baselines
        with daily random variation of +/- 20-30% to simulate real
        performance fluctuations.
        """
        config = self._get_platform_config()

        # Daily variation factor
        variation = self.random.uniform(0.7, 1.3)

        impressions = int(base_impressions * variation)
        ctr = config["typical_ctr"] * self.random.uniform(0.8, 1.2)
        clicks = max(1, int(impressions * ctr))
        cpc = config["typical_cpc"] * self.random.uniform(0.85, 1.15)
        spend = round(clicks * cpc, 2)

        cvr = config["typical_cvr"] * self.random.uniform(0.7, 1.3)
        conversions = max(1, int(clicks * cvr))

        aov = config["typical_aov"] * self.random.uniform(0.8, 1.2)
        revenue = round(conversions * aov, 2)

        # Respect budget cap
        spend = min(spend, campaign.daily_budget * variation)
        spend = round(spend, 2)

        return AdPerformanceRecord(
            date=date,
            campaign_id=campaign.id,
            campaign_name=campaign.name,
            platform=self.platform_name,
            impressions=impressions,
            clicks=clicks,
            spend=spend,
            conversions=conversions,
            revenue=revenue,
        )

    @abc.abstractmethod
    def _get_platform_config(self) -> dict[str, Any]:
        """Return platform-specific performance baselines.

        Must return a dict with keys:
          typical_ctr, typical_cpc, typical_cvr, typical_aov
        """
        ...


# ---------------------------------------------------------------------------
# Google Ads connector
# ---------------------------------------------------------------------------


class GoogleAdsConnector(AdPlatformConnector):
    """Google Ads connector — Search, Display, YouTube, Shopping, Discovery.

    Typical benchmarks (2024-2026):
      - Search CTR:      3-5%
      - Display CTR:     0.3-0.8%
      - Avg CPC:         $2.00-$3.00 (Search)
      - Avg CVR:         3-5%
    """

    def __init__(self, seed: int = 42):
        super().__init__("Google Ads", seed)
        self._campaign_templates = [
            {"name": "Search - Brand {product}",           "type": "Search",
             "budget_range": (5000, 25000), "base_impressions": (5000, 15000)},
            {"name": "Display - Prospecting {segment}",    "type": "Display",
             "budget_range": (3000, 15000), "base_impressions": (20000, 60000)},
            {"name": "YouTube - Awareness {campaign}",      "type": "Video",
             "budget_range": (4000, 20000), "base_impressions": (10000, 40000)},
            {"name": "Shopping - {product}",                "type": "Shopping",
             "budget_range": (5000, 30000), "base_impressions": (3000, 10000)},
            {"name": "Discovery - {audience}",              "type": "Discovery",
             "budget_range": (2000, 10000), "base_impressions": (8000, 25000)},
        ]

    def fetch_campaigns(self) -> list[CampaignConfig]:
        campaigns: list[CampaignConfig] = []
        products  = ["Analytics Pro", "Data Suite", "Marketing Cloud"]
        segments  = ["Enterprise", "SMB", "Mid-Market"]
        audiences = ["Lookalike", "In-Market", "Custom Intent"]
        now = datetime(2026, 6, 1)

        for i, tmpl in enumerate(self._campaign_templates):
            name = tmpl["name"].format(
                product=self.random.choice(products),
                segment=self.random.choice(segments),
                campaign="Brand",
                audience=self.random.choice(audiences),
            )
            budget = self.random.uniform(*tmpl["budget_range"])
            start_offset = self.random.randint(15, 90)
            duration = self.random.randint(21, 45)

            campaigns.append(CampaignConfig(
                id=f"GA-{i + 1:04d}",
                name=name,
                platform="Google Ads",
                type=tmpl["type"],
                budget=round(budget, 2),
                start_date=now - timedelta(days=start_offset),
                end_date=now - timedelta(days=start_offset - duration),
                target_audience=self.random.choice(segments),
            ))
        return campaigns

    def fetch_performance(
        self, campaign: CampaignConfig, start_date: datetime, end_date: datetime
    ) -> list[AdPerformanceRecord]:
        records: list[AdPerformanceRecord] = []
        tmpl = next(
            (t for t in self._campaign_templates if t["type"] in campaign.type),
            self._campaign_templates[0],
        )
        base_impressions = self.random.randint(*tmpl["base_impressions"])

        current = max(start_date, campaign.start_date)
        end = min(end_date, campaign.end_date)
        while current <= end:
            records.append(self._generate_daily_performance(campaign, current, base_impressions))
            current += timedelta(days=1)
        return records

    def _get_platform_config(self) -> dict[str, Any]:
        return {
            "typical_ctr": 0.035,
            "typical_cpc": 2.50,
            "typical_cvr": 0.04,
            "typical_aov": 150.0,
        }


# ---------------------------------------------------------------------------
# Meta Ads connector
# ---------------------------------------------------------------------------


class MetaAdsConnector(AdPlatformConnector):
    """Meta/Facebook Ads connector — Feed, Stories, Reels, Messenger, Audience Network.

    Typical benchmarks (2024-2026):
      - Feed CTR:       1-2%
      - Stories CTR:    0.5-1.5%
      - Avg CPC:        $1.00-$1.50
      - Avg CVR:        2-4%
    """

    def __init__(self, seed: int = 42):
        super().__init__("Meta Ads", seed)
        self._campaign_templates = [
            {"name": "Feed - {objective} {audience}",   "type": "Awareness",
             "budget_range": (3000, 15000), "base_impressions": (15000, 50000)},
            {"name": "Stories - {product} Showcase",     "type": "Consideration",
             "budget_range": (2000, 10000), "base_impressions": (10000, 30000)},
            {"name": "Reels - Viral {campaign}",         "type": "Awareness",
             "budget_range": (2000, 12000), "base_impressions": (20000, 60000)},
            {"name": "Retargeting - {segment} Abandoned", "type": "Conversion",
             "budget_range": (3000, 8000), "base_impressions": (3000, 10000)},
        ]

    def fetch_campaigns(self) -> list[CampaignConfig]:
        campaigns: list[CampaignConfig] = []
        objectives = ["Brand Awareness", "Reach", "Engagement"]
        audiences  = ["Lookalike 1%", "Interest Based", "Custom Audience"]
        products   = ["Analytics Pro", "Data Suite"]
        segments   = ["Cart Abandoners", "Site Visitors", "Past Customers"]
        now = datetime(2026, 6, 1)

        for i, tmpl in enumerate(self._campaign_templates):
            name = tmpl["name"].format(
                objective=self.random.choice(objectives),
                audience=self.random.choice(audiences),
                product=self.random.choice(products),
                campaign="Creative",
                segment=self.random.choice(segments),
            )
            budget = self.random.uniform(*tmpl["budget_range"])
            start_offset = self.random.randint(10, 60)
            duration = self.random.randint(14, 30)

            campaigns.append(CampaignConfig(
                id=f"META-{i + 1:04d}",
                name=name,
                platform="Meta Ads",
                type=tmpl["type"],
                budget=round(budget, 2),
                start_date=now - timedelta(days=start_offset),
                end_date=now - timedelta(days=start_offset - duration),
                target_audience=self.random.choice(audiences),
            ))
        return campaigns

    def fetch_performance(
        self, campaign: CampaignConfig, start_date: datetime, end_date: datetime
    ) -> list[AdPerformanceRecord]:
        records: list[AdPerformanceRecord] = []
        tmpl = self.random.choice(self._campaign_templates)
        base_impressions = self.random.randint(*tmpl["base_impressions"])

        current = max(start_date, campaign.start_date)
        end = min(end_date, campaign.end_date)
        while current <= end:
            records.append(self._generate_daily_performance(campaign, current, base_impressions))
            current += timedelta(days=1)
        return records

    def _get_platform_config(self) -> dict[str, Any]:
        return {
            "typical_ctr": 0.012,
            "typical_cpc": 1.20,
            "typical_cvr": 0.025,
            "typical_aov": 120.0,
        }


# ---------------------------------------------------------------------------
# LinkedIn Ads connector
# ---------------------------------------------------------------------------


class LinkedInAdsConnector(AdPlatformConnector):
    """LinkedIn Ads connector — Sponsored Content, InMail, Text, Dynamic, Video.

    Typical benchmarks (2024-2026):
      - Sponsored Content CTR:  0.4-0.8%
      - InMail CTR:            1-3%
      - Avg CPC:               $5.00-$8.00 (highest among platforms)
      - Avg CVR:               1-2% (B2B focus)
      - Avg AOV:               $300-$700 (high-value B2B)
    """

    def __init__(self, seed: int = 42):
        super().__init__("LinkedIn Ads", seed)
        self._campaign_templates = [
            {"name": "Sponsored Content - {topic} {audience}",  "type": "Awareness",
             "budget_range": (5000, 25000), "base_impressions": (5000, 20000)},
            {"name": "InMail - {vertical} Outreach",            "type": "Conversion",
             "budget_range": (8000, 30000), "base_impressions": (1000, 5000)},
            {"name": "Text Ads - {product} {segment}",          "type": "Consideration",
             "budget_range": (3000, 15000), "base_impressions": (8000, 25000)},
            {"name": "Video Ads - Thought Leadership {topic}",  "type": "Awareness",
             "budget_range": (5000, 20000), "base_impressions": (4000, 15000)},
        ]

    def fetch_campaigns(self) -> list[CampaignConfig]:
        campaigns: list[CampaignConfig] = []
        topics     = ["Data Strategy", "Digital Transformation", "AI/ML"]
        audiences  = ["Enterprise Decision Makers", "SMB Owners", "IT Professionals"]
        verticals  = ["Healthcare", "Finance", "Technology"]
        products   = ["Analytics Pro", "Insights Platform"]
        segments   = ["C-Level", "Directors", "Managers"]
        now = datetime(2026, 6, 1)

        for i, tmpl in enumerate(self._campaign_templates):
            name = tmpl["name"].format(
                topic=self.random.choice(topics),
                audience=self.random.choice(audiences),
                vertical=self.random.choice(verticals),
                product=self.random.choice(products),
                segment=self.random.choice(segments),
            )
            budget = self.random.uniform(*tmpl["budget_range"])
            start_offset = self.random.randint(20, 90)
            duration = self.random.randint(21, 60)

            campaigns.append(CampaignConfig(
                id=f"LI-{i + 1:04d}",
                name=name,
                platform="LinkedIn Ads",
                type=tmpl["type"],
                budget=round(budget, 2),
                start_date=now - timedelta(days=start_offset),
                end_date=now - timedelta(days=start_offset - duration),
                target_audience=self.random.choice(audiences),
            ))
        return campaigns

    def fetch_performance(
        self, campaign: CampaignConfig, start_date: datetime, end_date: datetime
    ) -> list[AdPerformanceRecord]:
        records: list[AdPerformanceRecord] = []
        tmpl = self.random.choice(self._campaign_templates)
        base_impressions = self.random.randint(*tmpl["base_impressions"])

        current = max(start_date, campaign.start_date)
        end = min(end_date, campaign.end_date)
        while current <= end:
            records.append(self._generate_daily_performance(campaign, current, base_impressions))
            current += timedelta(days=1)
        return records

    def _get_platform_config(self) -> dict[str, Any]:
        return {
            "typical_ctr": 0.006,
            "typical_cpc": 6.50,
            "typical_cvr": 0.015,
            "typical_aov": 500.0,
        }


# ---------------------------------------------------------------------------
# TikTok Ads connector
# ---------------------------------------------------------------------------


class TikTokAdsConnector(AdPlatformConnector):
    """TikTok Ads connector — In-Feed, Brand Takeover, Hashtag Challenge, etc.

    Typical benchmarks (2024-2026):
      - In-Feed CTR:      0.5-1.5%
      - Avg CPC:          $0.50-$1.00 (lowest among major platforms)
      - Avg CVR:          1-2%
      - Impressions:      Very high (viral potential)
    """

    def __init__(self, seed: int = 42):
        super().__init__("TikTok Ads", seed)
        self._campaign_templates = [
            {"name": "In-Feed - {product} {audience}",   "type": "Awareness",
             "budget_range": (2000, 10000), "base_impressions": (30000, 100000)},
            {"name": "Brand Takeover - {campaign} Launch", "type": "Awareness",
             "budget_range": (15000, 50000), "base_impressions": (100000, 500000)},
            {"name": "Hashtag Challenge - #{hashtag}",    "type": "Engagement",
             "budget_range": (10000, 30000), "base_impressions": (50000, 200000)},
            {"name": "Spark Ads - {creator} Collab",      "type": "Consideration",
             "budget_range": (3000, 15000), "base_impressions": (20000, 80000)},
        ]

    def fetch_campaigns(self) -> list[CampaignConfig]:
        campaigns: list[CampaignConfig] = []
        products  = ["Analytics Pro", "Data Suite"]
        audiences = ["Gen Z", "Millennials", "Gen X"]
        hashtags  = ["DataDriven", "MarketingAnalytics", "GrowWithData"]
        creators  = ["TechTikToker", "DataWithSam", "AnalyticsAnna"]
        now = datetime(2026, 6, 1)

        for i, tmpl in enumerate(self._campaign_templates):
            name = tmpl["name"].format(
                product=self.random.choice(products),
                audience=self.random.choice(audiences),
                campaign="Viral",
                hashtag=self.random.choice(hashtags),
                creator=self.random.choice(creators),
            )
            budget = self.random.uniform(*tmpl["budget_range"])
            start_offset = self.random.randint(5, 45)
            duration = self.random.randint(7, 21)

            campaigns.append(CampaignConfig(
                id=f"TT-{i + 1:04d}",
                name=name,
                platform="TikTok Ads",
                type=tmpl["type"],
                budget=round(budget, 2),
                start_date=now - timedelta(days=start_offset),
                end_date=now - timedelta(days=start_offset - duration),
                target_audience=self.random.choice(audiences),
            ))
        return campaigns

    def fetch_performance(
        self, campaign: CampaignConfig, start_date: datetime, end_date: datetime
    ) -> list[AdPerformanceRecord]:
        records: list[AdPerformanceRecord] = []
        tmpl = self.random.choice(self._campaign_templates)
        base_impressions = self.random.randint(*tmpl["base_impressions"])

        current = max(start_date, campaign.start_date)
        end = min(end_date, campaign.end_date)
        while current <= end:
            records.append(self._generate_daily_performance(campaign, current, base_impressions))
            current += timedelta(days=1)
        return records

    def _get_platform_config(self) -> dict[str, Any]:
        return {
            "typical_ctr": 0.008,
            "typical_cpc": 0.80,
            "typical_cvr": 0.015,
            "typical_aov": 80.0,
        }


# ---------------------------------------------------------------------------
# Factory & helper functions
# ---------------------------------------------------------------------------


def create_connector(platform: str, seed: int = 42) -> AdPlatformConnector:
    """Factory function to create the appropriate platform connector.

    Args:
        platform: One of ``"google_ads"``, ``"meta_ads"``,
                  ``"linkedin_ads"``, or ``"tiktok_ads"``.
        seed: Random seed for reproducible results.

    Returns:
        An ``AdPlatformConnector`` instance for the specified platform.
    """
    mapping: dict[str, type[AdPlatformConnector]] = {
        "google_ads": GoogleAdsConnector,
        "meta_ads": MetaAdsConnector,
        "linkedin_ads": LinkedInAdsConnector,
        "tiktok_ads": TikTokAdsConnector,
    }
    cls = mapping.get(platform)
    if cls is None:
        raise ValueError(
            f"Unknown platform: {platform!r}. "
            f"Choose from {list(mapping.keys())}"
        )
    return cls(seed=seed)


def fetch_all_platforms(
    seed: int = 42,
    lookback_days: int = 60,
) -> dict[str, list[AdPerformanceRecord]]:
    """Fetch performance data from all supported platforms.

    Args:
        seed: Random seed for reproducibility.
        lookback_days: How many days of history to fetch.

    Returns:
        Dict mapping display platform name -> list of AdPerformanceRecord.
    """
    now = datetime(2026, 6, 1)
    start = now - timedelta(days=lookback_days)
    platform_keys = ["google_ads", "meta_ads", "linkedin_ads", "tiktok_ads"]
    all_data: dict[str, list[AdPerformanceRecord]] = {}

    for key in platform_keys:
        connector = create_connector(key, seed)
        campaigns = connector.fetch_campaigns()
        platform_data: list[AdPerformanceRecord] = []
        for camp in campaigns:
            platform_data.extend(connector.fetch_performance(camp, start, now))
        all_data[connector.platform_name] = platform_data

    return all_data
