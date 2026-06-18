"""Generate pre-aggregated data for dashboards and BI tools.

Produces daily performance by platform, campaign comparison,
channel mix analysis, and trend analysis (WoW, MoM).
"""

from __future__ import annotations

import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

_root = str(Path(__file__).resolve().parent.parent)
if _root not in sys.path:
    sys.path.insert(0, _root)

from pipelines.kpi_calculator import safe_divide


# ---------------------------------------------------------------------------
# Aggregation helpers
# ---------------------------------------------------------------------------

def _get(rec: dict[str, Any] | Any, key: str):
    """Get an attribute from a dict or object."""
    return rec[key] if isinstance(rec, dict) else getattr(rec, key)


def _add(acc: dict[str, Any], rec: Any, keys: list[str]) -> None:
    """Accumulate numeric values from a record into a dict."""
    for k in keys:
        if isinstance(rec, dict):
            acc[k] += rec[k]
        else:
            acc[k] += getattr(rec, k)


# ---------------------------------------------------------------------------
# Public aggregation functions
# ---------------------------------------------------------------------------


def aggregate_daily_by_platform(
    performance_records: list[Any],
) -> list[dict[str, Any]]:
    """Aggregate daily performance metrics grouped by platform.

    Returns:
        List of dicts with keys: date, platform, impressions, clicks, spend,
        conversions, revenue, ctr, cpc, cpa, roas.
    """
    key_t = tuple[datetime, str]
    daily: dict[key_t, dict[str, Any]] = defaultdict(
        lambda: {"impressions": 0, "clicks": 0, "spend": 0.0,
                 "conversions": 0, "revenue": 0.0},
    )

    for rec in performance_records:
        k: key_t = (_get(rec, "date"), _get(rec, "platform"))
        _add(daily[k], rec, ["impressions", "clicks", "spend", "conversions", "revenue"])

    result = []
    for (date, platform), metrics in sorted(daily.items()):
        result.append({
            "date": date.isoformat(),
            "platform": platform,
            "impressions": metrics["impressions"],
            "clicks": metrics["clicks"],
            "spend": round(metrics["spend"], 2),
            "conversions": metrics["conversions"],
            "revenue": round(metrics["revenue"], 2),
            "ctr": round(safe_divide(metrics["clicks"], metrics["impressions"]), 6),
            "cpc": round(safe_divide(metrics["spend"], metrics["clicks"]), 2),
            "cpa": round(safe_divide(metrics["spend"], metrics["conversions"]), 2),
            "roas": round(safe_divide(metrics["revenue"], metrics["spend"]), 4),
        })
    return result


def aggregate_campaign_comparison(
    performance_records: list[Any],
) -> list[dict[str, Any]]:
    """Aggregate metrics by campaign for side-by-side comparison views.

    Returns:
        List of dicts with campaign-level rollups: total/daily metrics.
    """
    by_campaign: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "platform": "", "impressions": 0, "clicks": 0,
            "spend": 0.0, "conversions": 0, "revenue": 0.0, "days": set(),
        },
    )
    campaign_names: dict[str, str] = {}

    for rec in performance_records:
        cid = _get(rec, "campaign_id")
        by_campaign[cid]["platform"] = _get(rec, "platform")
        by_campaign[cid]["impressions"] += _get(rec, "impressions")
        by_campaign[cid]["clicks"] += _get(rec, "clicks")
        by_campaign[cid]["spend"] += _get(rec, "spend")
        by_campaign[cid]["conversions"] += _get(rec, "conversions")
        by_campaign[cid]["revenue"] += _get(rec, "revenue")
        by_campaign[cid]["days"].add(_get(rec, "date"))
        campaign_names[cid] = _get(rec, "campaign_name")

    result = []
    for cid, m in sorted(by_campaign.items()):
        days = len(m["days"])
        result.append({
            "campaign_id": cid,
            "campaign_name": campaign_names[cid],
            "platform": m["platform"],
            "days_active": days,
            "total_impressions": m["impressions"],
            "total_clicks": m["clicks"],
            "total_spend": round(m["spend"], 2),
            "total_conversions": m["conversions"],
            "total_revenue": round(m["revenue"], 2),
            "daily_avg_spend": round(m["spend"] / days, 2) if days else 0.0,
            "ctr": round(safe_divide(m["clicks"], m["impressions"]), 6),
            "cpc": round(safe_divide(m["spend"], m["clicks"]), 2),
            "cpa": round(safe_divide(m["spend"], m["conversions"]), 2),
            "roas": round(safe_divide(m["revenue"], m["spend"]), 4),
        })
    return result


def aggregate_channel_mix(
    performance_records: list[Any],
    attribution_results: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyse spend distribution and performance by platform.

    Args:
        performance_records: Raw performance data.
        attribution_results: Optional attribution data for comparison.

    Returns:
        Dict with ``total_spend`` and ``spend_breakdown`` sections.
    """
    platform_totals: dict[str, dict[str, float]] = defaultdict(
        lambda: {"spend": 0.0, "impressions": 0, "clicks": 0,
                 "conversions": 0, "revenue": 0.0},
    )

    for rec in performance_records:
        p = _get(rec, "platform")
        platform_totals[p]["spend"] += _get(rec, "spend")
        platform_totals[p]["impressions"] += _get(rec, "impressions")
        platform_totals[p]["clicks"] += _get(rec, "clicks")
        platform_totals[p]["conversions"] += _get(rec, "conversions")
        platform_totals[p]["revenue"] += _get(rec, "revenue")

    total_spend = sum(m["spend"] for m in platform_totals.values())
    spend_breakdown = []
    for platform, m in sorted(platform_totals.items()):
        spend_breakdown.append({
            "platform": platform,
            "spend": round(m["spend"], 2),
            "share": round(m["spend"] / total_spend, 4) if total_spend else 0.0,
            "impressions": int(m["impressions"]),
            "clicks": int(m["clicks"]),
            "conversions": int(m["conversions"]),
            "revenue": round(m["revenue"], 2),
            "roas": round(safe_divide(m["revenue"], m["spend"]), 4),
        })

    return {
        "total_spend": round(total_spend, 2),
        "spend_breakdown": spend_breakdown,
    }


def calculate_trend(
    records: list[Any],
    current_period_start: datetime,
    period_days: int = 7,
) -> dict[str, Any]:
    """Calculate period-over-period trend (e.g. WoW) for key metrics.

    Args:
        records: Performance records.
        current_period_start: Start of the current period (inclusive).
        period_days: Length of each period in days (7 = WoW, 30 = MoM).

    Returns:
        Dict with ``current_period``, ``previous_period``, ``period_days``,
        and ``metrics`` (with current, previous, change_pct, direction).
    """
    period_end = current_period_start + timedelta(days=period_days)
    previous_start = current_period_start - timedelta(days=period_days)

    def _agg(start: datetime, end: datetime) -> dict[str, float]:
        acc: dict[str, float] = {"spend": 0.0, "revenue": 0.0,
                                  "impressions": 0, "clicks": 0, "conversions": 0}
        for rec in records:
            d = _get(rec, "date")
            if start <= d < end:
                _add(acc, rec, list(acc.keys()))
        return acc

    current = _agg(current_period_start, period_end)
    previous = _agg(previous_start, current_period_start)

    metrics = ["spend", "revenue", "impressions", "clicks", "conversions"]
    trend: dict[str, Any] = {}
    for m in metrics:
        curr_val = current[m]
        prev_val = previous[m]
        change = safe_divide(curr_val - prev_val, prev_val)
        trend[m] = {
            "current": round(curr_val, 2) if isinstance(curr_val, float) else curr_val,
            "previous": round(prev_val, 2) if isinstance(prev_val, float) else prev_val,
            "change_pct": round(change * 100, 2),
            "direction": "up" if change > 0 else ("down" if change < 0 else "flat"),
        }

    return {
        "period_days": period_days,
        "current_period": current_period_start.isoformat(),
        "previous_period": previous_start.isoformat(),
        "metrics": trend,
    }


def generate_dashboard_data(
    performance_records: list[Any],
    attribution_results: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate complete dashboard data package with all sections.

    Args:
        performance_records: All platform performance data.
        attribution_results: Optional attribution analysis results.

    Returns:
        Complete dashboard data dict with daily, campaign, channel,
        trend, and attribution sections.
    """
    now = datetime(2026, 6, 1)

    return {
        "daily_by_platform": aggregate_daily_by_platform(performance_records),
        "campaign_comparison": aggregate_campaign_comparison(performance_records),
        "channel_mix": aggregate_channel_mix(performance_records, attribution_results),
        "trends": {
            "weekly": calculate_trend(performance_records, now - timedelta(days=7), 7),
            "monthly": calculate_trend(performance_records, now - timedelta(days=30), 30),
        },
        "generated_at": now.isoformat(),
    }
