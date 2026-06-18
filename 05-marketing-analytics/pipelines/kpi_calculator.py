"""Marketing KPI calculator following industry-standard definitions.

KPIs calculated:
  - **ROAS**  (Return on Ad Spend)             = Revenue / Spend
  - **ROI**   (Return on Investment)           = (Revenue - Cost) / Cost
  - **CTR**   (Click-Through Rate)             = Clicks / Impressions
  - **CPC**   (Cost Per Click)                 = Spend / Clicks
  - **CPA**   (Cost Per Acquisition)           = Spend / Conversions
  - **CAC**   (Customer Acquisition Cost)      = Total Cost / New Customers
  - **CLTV**  (Customer Lifetime Value)        = AOV x Frequency x Lifespan
  - **ROMI**  (Return on Marketing Investment) = (Incremental Revenue - Marketing Cost) / Marketing Cost
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Data containers
# ---------------------------------------------------------------------------


@dataclass
class KPIResult:
    """Container for a KPI calculation result with metadata."""

    name: str
    value: float
    formula: str
    unit: str
    interpretation: str = ""


@dataclass
class CampaignKPI:
    """Derived KPIs for a specific campaign or grouping."""

    campaign_id: str
    campaign_name: str
    platform: str
    impressions: int
    clicks: int
    spend: float
    conversions: int
    revenue: float
    roas: float = 0.0
    roi: float = 0.0
    ctr: float = 0.0
    cpc: float = 0.0
    cpa: float = 0.0

    @classmethod
    def from_metrics(
        cls,
        campaign_id: str,
        campaign_name: str,
        platform: str,
        impressions: int,
        clicks: int,
        spend: float,
        conversions: int,
        revenue: float,
    ) -> "CampaignKPI":
        kpi = cls(
            campaign_id=campaign_id,
            campaign_name=campaign_name,
            platform=platform,
            impressions=impressions,
            clicks=clicks,
            spend=spend,
            conversions=conversions,
            revenue=revenue,
        )
        kpi._calculate()
        return kpi

    def _calculate(self) -> None:
        self.roas = safe_divide(self.revenue, self.spend)
        self.roi = safe_divide(self.revenue - self.spend, self.spend)
        self.ctr = safe_divide(self.clicks, self.impressions)
        self.cpc = safe_divide(self.spend, self.clicks)
        self.cpa = safe_divide(self.spend, self.conversions)


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------


def safe_divide(numerator: float, denominator: float) -> float:
    """Return ``numerator / denominator``, or ``0.0`` on division-by-zero."""
    if denominator == 0:
        return 0.0
    return numerator / denominator


# ---------------------------------------------------------------------------
# Individual KPI functions
# ---------------------------------------------------------------------------


def calculate_roas(revenue: float, spend: float) -> KPIResult:
    """Return on Ad Spend = Revenue / Spend.

    Measures how much revenue is generated for each dollar spent on ads.
    ROAS > 1 means positive return; ROAS > 4 is typically considered good.
    """
    value = safe_divide(revenue, spend)
    return KPIResult(
        name="ROAS",
        value=value,
        formula="Revenue / Spend",
        unit="ratio",
        interpretation=(
            f"Each $1 spent generates ${value:.2f} in revenue. "
            f"{'Good' if value >= 4 else 'Needs improvement' if value >= 1 else 'Loss-making'} performance."
        ),
    )


def calculate_roi(revenue: float, cost: float) -> KPIResult:
    """Return on Investment = (Revenue - Cost) / Cost.

    Measures overall profitability of marketing investment.
    ROI > 0 means profitable; ROI = 1.0 (100%) means doubled investment.
    """
    value = safe_divide(revenue - cost, cost)
    return KPIResult(
        name="ROI",
        value=value,
        formula="(Revenue - Cost) / Cost",
        unit="ratio",
        interpretation=(
            f"{value * 100:.1f}% return on marketing investment. "
            f"{'Profitable' if value > 0 else 'Break-even' if value == 0 else 'Loss-making'}."
        ),
    )


def calculate_ctr(clicks: int, impressions: int) -> KPIResult:
    """Click-Through Rate = Clicks / Impressions.

    Measures how often people click on ads after seeing them.
    Industry benchmarks: Search ~3-5%, Display ~0.5-1%, Social ~1-2%.
    """
    value = safe_divide(clicks, impressions)
    return KPIResult(
        name="CTR",
        value=value,
        formula="Clicks / Impressions",
        unit="percentage",
        interpretation=f"{value * 100:.2f}% of impressions resulted in clicks.",
    )


def calculate_cpc(spend: float, clicks: int) -> KPIResult:
    """Cost Per Click = Spend / Clicks.

    Measures average cost for each ad click.
    Lower is generally better but varies significantly by platform and industry.
    """
    value = safe_divide(spend, clicks)
    return KPIResult(
        name="CPC",
        value=value,
        formula="Spend / Clicks",
        unit="currency",
        interpretation=f"Average cost per click: ${value:.2f}.",
    )


def calculate_cpa(spend: float, conversions: int) -> KPIResult:
    """Cost Per Acquisition = Spend / Conversions.

    Measures average cost to acquire a customer.
    Critical for understanding customer acquisition efficiency.
    """
    value = safe_divide(spend, conversions)
    return KPIResult(
        name="CPA",
        value=value,
        formula="Spend / Conversions",
        unit="currency",
        interpretation=f"Average cost per conversion: ${value:.2f}.",
    )


def calculate_cac(total_marketing_cost: float, new_customers: int) -> KPIResult:
    """Customer Acquisition Cost = Total Sales & Marketing Cost / New Customers.

    Measures total cost to acquire a new customer, including all sales
    and marketing expenses (not just ad spend).
    CAC should be less than CLTV for sustainable business.
    """
    value = safe_divide(total_marketing_cost, new_customers)
    return KPIResult(
        name="CAC",
        value=value,
        formula="Total Sales & Marketing Cost / New Customers",
        unit="currency",
        interpretation=f"Average cost to acquire one customer: ${value:.2f}.",
    )


def calculate_cltv(
    avg_purchase_value: float,
    purchase_frequency: float,
    customer_lifespan: float,
) -> KPIResult:
    """Customer Lifetime Value = AOV x Frequency x Lifespan.

    Predicts total revenue a business can expect from a single customer.
    CLTV should be at least 3x CAC for healthy business economics.
    """
    value = avg_purchase_value * purchase_frequency * customer_lifespan
    return KPIResult(
        name="CLTV",
        value=value,
        formula="Avg Purchase Value x Purchase Frequency x Customer Lifespan",
        unit="currency",
        interpretation=(
            f"Estimated lifetime value per customer: ${value:.2f}. "
            f"Total purchases: {customer_lifespan * purchase_frequency:.0f} x ${avg_purchase_value:.2f}."
        ),
    )


def calculate_romi(
    incremental_revenue: float,
    marketing_cost: float,
) -> KPIResult:
    """Return on Marketing Investment = (Incremental Revenue - Marketing Cost) / Marketing Cost.

    Measures true marketing efficiency by comparing incremental revenue
    (above baseline) to marketing cost. Unlike ROAS, ROMI accounts for
    revenue that would have happened without marketing.
    """
    value = safe_divide(incremental_revenue - marketing_cost, marketing_cost)
    return KPIResult(
        name="ROMI",
        value=value,
        formula="(Incremental Revenue - Marketing Cost) / Marketing Cost",
        unit="ratio",
        interpretation=(
            f"{value * 100:.1f}% return on marketing investment. "
            f"Each $1 in marketing generated ${safe_divide(incremental_revenue, marketing_cost):.2f} in incremental revenue."
        ),
    )


# ---------------------------------------------------------------------------
# Aggregated calculations
# ---------------------------------------------------------------------------


def calculate_all_campaign_kpis(
    performance_records: list[dict[str, Any]],
) -> list[CampaignKPI]:
    """Aggregate performance data and calculate KPIs per campaign.

    Args:
        performance_records: List of AdPerformance records as dicts or objects.

    Returns:
        List of ``CampaignKPI`` objects with all metrics calculated.
    """
    agg: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"impressions": 0, "clicks": 0, "spend": 0.0,
                 "conversions": 0, "revenue": 0.0, "name": "", "platform": ""},
    )

    for rec in performance_records:
        cid = rec["campaign_id"] if isinstance(rec, dict) else rec.campaign_id
        cname = rec["campaign_name"] if isinstance(rec, dict) else rec.campaign_name
        plat = rec["platform"] if isinstance(rec, dict) else rec.platform

        agg[cid]["name"] = cname
        agg[cid]["platform"] = plat
        agg[cid]["impressions"] += _get_int(rec, "impressions")
        agg[cid]["clicks"] += _get_int(rec, "clicks")
        agg[cid]["spend"] += _get_float(rec, "spend")
        agg[cid]["conversions"] += _get_int(rec, "conversions")
        agg[cid]["revenue"] += _get_float(rec, "revenue")

    return [
        CampaignKPI.from_metrics(
            campaign_id=cid,
            campaign_name=m["name"],
            platform=m["platform"],
            impressions=m["impressions"],
            clicks=m["clicks"],
            spend=m["spend"],
            conversions=m["conversions"],
            revenue=m["revenue"],
        )
        for cid, m in agg.items()
    ]


def calculate_summary_kpis(
    total_performance: list[dict[str, Any]],
) -> dict[str, KPIResult]:
    """Calculate summary KPIs aggregated across all marketing performance.

    Args:
        total_performance: All performance records across all platforms.

    Returns:
        Dict mapping KPI name (e.g. ``"roas"``) to ``KPIResult``.
    """
    totals = {"impressions": 0, "clicks": 0, "spend": 0.0, "conversions": 0, "revenue": 0.0}

    for rec in total_performance:
        totals["impressions"] += _get_int(rec, "impressions")
        totals["clicks"] += _get_int(rec, "clicks")
        totals["spend"] += _get_float(rec, "spend")
        totals["conversions"] += _get_int(rec, "conversions")
        totals["revenue"] += _get_float(rec, "revenue")

    return {
        "roas": calculate_roas(totals["revenue"], totals["spend"]),
        "roi": calculate_roi(totals["revenue"], totals["spend"]),
        "ctr": calculate_ctr(totals["clicks"], totals["impressions"]),
        "cpc": calculate_cpc(totals["spend"], totals["clicks"]),
        "cpa": calculate_cpa(totals["spend"], totals["conversions"]),
    }


def _get_int(rec: dict[str, Any] | Any, key: str) -> int:
    return rec[key] if isinstance(rec, dict) else getattr(rec, key)


def _get_float(rec: dict[str, Any] | Any, key: str) -> float:
    return float(rec[key] if isinstance(rec, dict) else getattr(rec, key))
