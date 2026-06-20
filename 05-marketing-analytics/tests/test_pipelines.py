"""Tests for pipeline components — connectors, KPIs, and data quality.

Validates that:
  - All platform connectors return valid campaign and performance data
  - KPI calculations match expected mathematical results
  - Dashboard aggregations produce correct rollups
  - Edge cases (zero values, empty lists) are handled gracefully
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

pytestmark = pytest.mark.integration

from pipelines.ad_platform_connector import (
    GoogleAdsConnector,
    MetaAdsConnector,
    LinkedInAdsConnector,
    TikTokAdsConnector,
    create_connector,
    fetch_all_platforms,
    AdPerformanceRecord,
    CampaignConfig,
)
from pipelines.kpi_calculator import (
    safe_divide,
    calculate_roas,
    calculate_roi,
    calculate_ctr,
    calculate_cpc,
    calculate_cpa,
    calculate_cac,
    calculate_cltv,
    calculate_romi,
    calculate_summary_kpis,
    calculate_all_campaign_kpis,
    CampaignKPI,
)
from pipelines.dashboard_data import (
    aggregate_daily_by_platform,
    aggregate_campaign_comparison,
    aggregate_channel_mix,
    calculate_trend,
)


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

def _assert_approx(actual: float, expected: float, tol: float = 1e-3) -> None:
    assert abs(actual - expected) <= tol, f"Expected {expected}, got {actual}"


# ---------------------------------------------------------------------------
# safe_divide
# ---------------------------------------------------------------------------

def test_safe_divide_normal() -> None:
    assert safe_divide(10, 2) == 5.0
    print("  PASSED  test_safe_divide_normal")


def test_safe_divide_by_zero() -> None:
    assert safe_divide(10, 0) == 0.0
    print("  PASSED  test_safe_divide_by_zero")


def test_safe_divide_zero_numerator() -> None:
    assert safe_divide(0, 5) == 0.0
    print("  PASSED  test_safe_divide_zero_numerator")


# ---------------------------------------------------------------------------
# KPI functions
# ---------------------------------------------------------------------------

def test_calculate_roas() -> None:
    r = calculate_roas(1000, 200)
    assert r.name == "ROAS"
    assert r.value == 5.0
    assert r.unit == "ratio"
    print("  PASSED  test_calculate_roas")


def test_calculate_roas_zero_spend() -> None:
    assert calculate_roas(1000, 0).value == 0.0
    print("  PASSED  test_calculate_roas_zero_spend")


def test_calculate_roi_positive() -> None:
    r = calculate_roi(1000, 800)
    _assert_approx(r.value, 0.25)
    print("  PASSED  test_calculate_roi_positive")


def test_calculate_roi_negative() -> None:
    r = calculate_roi(500, 800)
    _assert_approx(r.value, -0.375)
    print("  PASSED  test_calculate_roi_negative")


def test_calculate_ctr() -> None:
    assert calculate_ctr(50, 1000).value == 0.05
    print("  PASSED  test_calculate_ctr")


def test_calculate_cpc() -> None:
    assert calculate_cpc(100, 50).value == 2.0
    print("  PASSED  test_calculate_cpc")


def test_calculate_cpa() -> None:
    assert calculate_cpa(500, 10).value == 50.0
    print("  PASSED  test_calculate_cpa")


def test_calculate_cac() -> None:
    assert calculate_cac(50000, 100).value == 500.0
    print("  PASSED  test_calculate_cac")


def test_calculate_cltv() -> None:
    assert calculate_cltv(50, 4, 5).value == 1000.0
    print("  PASSED  test_calculate_cltv")


def test_calculate_romi() -> None:
    assert calculate_romi(3000, 1000).value == 2.0
    print("  PASSED  test_calculate_romi")


def test_calculate_romi_negative() -> None:
    r = calculate_romi(500, 1000)
    _assert_approx(r.value, -0.5)
    print("  PASSED  test_calculate_romi_negative")


# ---------------------------------------------------------------------------
# CampaignKPI
# ---------------------------------------------------------------------------

def test_campaign_kpi_from_metrics() -> None:
    kpi = CampaignKPI.from_metrics(
        "CAMP-001", "Test", "Google Ads",
        10000, 500, 1000.0, 50, 5000.0,
    )
    assert kpi.roas == 5.0
    assert kpi.roi == 4.0
    assert kpi.ctr == 0.05
    assert kpi.cpc == 2.0
    assert kpi.cpa == 20.0
    print("  PASSED  test_campaign_kpi_from_metrics")


def test_campaign_kpi_zero_metrics() -> None:
    kpi = CampaignKPI.from_metrics("C-1", "Zero", "Meta", 0, 0, 0.0, 0, 0.0)
    assert kpi.roas == 0.0
    assert kpi.roi == 0.0
    assert kpi.ctr == 0.0
    assert kpi.cpc == 0.0
    assert kpi.cpa == 0.0
    print("  PASSED  test_campaign_kpi_zero_metrics")


# ---------------------------------------------------------------------------
# Connectors
# ---------------------------------------------------------------------------

def test_google_ads_connector_campaigns() -> None:
    conn = GoogleAdsConnector(seed=42)
    campaigns = conn.fetch_campaigns()
    assert len(campaigns) > 0
    for c in campaigns:
        assert c.platform == "Google Ads"
        assert c.budget > 0
        assert c.start_date < c.end_date
        assert c.daily_budget > 0
    print(f"  PASSED  test_google_ads_connector_campaigns ({len(campaigns)} campaigns)")


def test_google_ads_connector_performance() -> None:
    conn = GoogleAdsConnector(seed=42)
    campaigns = conn.fetch_campaigns()
    now = datetime(2026, 6, 1)
    start = now - timedelta(days=30)
    all_records = []
    for camp in campaigns:
        all_records.extend(conn.fetch_performance(camp, start, now))
    assert len(all_records) > 0
    for r in all_records:
        assert r.platform == "Google Ads"
        assert r.impressions > 0
        assert r.clicks > 0
        assert r.spend > 0
        assert r.revenue >= 0
    print(f"  PASSED  test_google_ads_connector_performance ({len(all_records)} records)")


def test_meta_ads_connector() -> None:
    conn = MetaAdsConnector(seed=42)
    campaigns = conn.fetch_campaigns()
    assert len(campaigns) > 0
    assert all(c.platform == "Meta Ads" for c in campaigns)
    print(f"  PASSED  test_meta_ads_connector ({len(campaigns)} campaigns)")


def test_linkedin_ads_connector() -> None:
    conn = LinkedInAdsConnector(seed=42)
    campaigns = conn.fetch_campaigns()
    assert len(campaigns) > 0
    assert all(c.platform == "LinkedIn Ads" for c in campaigns)
    print(f"  PASSED  test_linkedin_ads_connector ({len(campaigns)} campaigns)")


def test_tiktok_ads_connector() -> None:
    conn = TikTokAdsConnector(seed=42)
    campaigns = conn.fetch_campaigns()
    assert len(campaigns) > 0
    assert all(c.platform == "TikTok Ads" for c in campaigns)
    print(f"  PASSED  test_tiktok_ads_connector ({len(campaigns)} campaigns)")


def test_create_connector() -> None:
    c = create_connector("google_ads")
    assert c.platform_name == "Google Ads"
    c = create_connector("meta_ads")
    assert c.platform_name == "Meta Ads"
    c = create_connector("linkedin_ads")
    assert c.platform_name == "LinkedIn Ads"
    c = create_connector("tiktok_ads")
    assert c.platform_name == "TikTok Ads"
    try:
        create_connector("unknown")
        assert False, "Should raise ValueError"
    except ValueError:
        pass
    print("  PASSED  test_create_connector")


def test_fetch_all_platforms() -> None:
    data = fetch_all_platforms(seed=42, lookback_days=30)
    assert len(data) == 4, f"Expected 4 platforms, got {len(data)}"
    for platform, records in data.items():
        assert len(records) > 0, f"{platform} returned no records"
    print("  PASSED  test_fetch_all_platforms")


def test_performance_record_properties() -> None:
    rec = AdPerformanceRecord(
        date=datetime(2026, 6, 1),
        campaign_id="C1", campaign_name="Test", platform="Google Ads",
        impressions=1000, clicks=50, spend=100.0, conversions=5, revenue=500.0,
    )
    assert rec.ctr == 0.05
    assert rec.cpc == 2.0
    assert rec.cpa == 20.0
    assert rec.roas == 5.0
    print("  PASSED  test_performance_record_properties")


def test_campaign_config_daily_budget() -> None:
    cfg = CampaignConfig(
        id="C1", name="Test", platform="Google Ads", type="Search",
        budget=3000.0,
        start_date=datetime(2026, 6, 1),
        end_date=datetime(2026, 7, 1),
        target_audience="Enterprise",
    )
    # June 1 to July 1 = 30 days
    assert cfg.daily_budget == 100.0  # 3000 / 30
    print("  PASSED  test_campaign_config_daily_budget")


def test_campaign_config_single_day() -> None:
    cfg = CampaignConfig(
        id="C1", name="Test", platform="Google Ads", type="Search",
        budget=100.0,
        start_date=datetime(2026, 6, 1),
        end_date=datetime(2026, 6, 1),
        target_audience="SMB",
    )
    assert cfg.daily_budget == 100.0
    print("  PASSED  test_campaign_config_single_day")


# ---------------------------------------------------------------------------
# Aggregated KPI calculations
# ---------------------------------------------------------------------------

def test_calculate_summary_kpis() -> None:
    records = [
        {"campaign_id": "1", "campaign_name": "C1", "platform": "Google Ads",
         "impressions": 10000, "clicks": 500, "spend": 1000.0,
         "conversions": 50, "revenue": 5000.0, "date": datetime(2026, 6, 1)},
        {"campaign_id": "2", "campaign_name": "C2", "platform": "Meta Ads",
         "impressions": 20000, "clicks": 300, "spend": 600.0,
         "conversions": 30, "revenue": 3000.0, "date": datetime(2026, 6, 1)},
    ]
    summary = calculate_summary_kpis(records)
    assert "roas" in summary
    assert "roi" in summary
    assert "ctr" in summary
    assert "cpc" in summary
    assert "cpa" in summary
    # revenue=8000, spend=1600 -> ROAS = 5.0
    _assert_approx(summary["roas"].value, 5.0)
    # clicks=800, impressions=30000 -> CTR = 0.02667
    _assert_approx(summary["ctr"].value, 0.02667, tol=1e-4)
    print("  PASSED  test_calculate_summary_kpis")


def test_calculate_all_campaign_kpis() -> None:
    records = [
        {"campaign_id": "C1", "campaign_name": "C1", "platform": "Google Ads",
         "impressions": 10000, "clicks": 500, "spend": 1000.0,
         "conversions": 50, "revenue": 5000.0, "date": datetime(2026, 6, 1)},
        {"campaign_id": "C1", "campaign_name": "C1", "platform": "Google Ads",
         "impressions": 5000, "clicks": 200, "spend": 400.0,
         "conversions": 20, "revenue": 2000.0, "date": datetime(2026, 6, 2)},
    ]
    results = calculate_all_campaign_kpis(records)
    assert len(results) == 1
    c1 = results[0]
    # totals: impressions=15000, clicks=700, spend=1400, conversions=70, revenue=7000
    assert c1.roas == 5.0  # 7000 / 1400
    _assert_approx(c1.ctr, 700 / 15000)
    _assert_approx(c1.cpc, 1400 / 700)
    _assert_approx(c1.cpa, 1400 / 70)
    print("  PASSED  test_calculate_all_campaign_kpis")


# ---------------------------------------------------------------------------
# Dashboard aggregations
# ---------------------------------------------------------------------------

def test_aggregate_daily_by_platform() -> None:
    now = datetime(2026, 6, 1)
    records = [
        {"campaign_id": "C1", "campaign_name": "C1", "platform": "Google Ads",
         "impressions": 1000, "clicks": 50, "spend": 100.0,
         "conversions": 5, "revenue": 500.0, "date": now},
        {"campaign_id": "C2", "campaign_name": "C2", "platform": "Meta Ads",
         "impressions": 2000, "clicks": 30, "spend": 60.0,
         "conversions": 3, "revenue": 300.0, "date": now},
    ]
    daily = aggregate_daily_by_platform(records)
    assert len(daily) == 2
    platforms = {d["platform"] for d in daily}
    assert platforms == {"Google Ads", "Meta Ads"}
    print("  PASSED  test_aggregate_daily_by_platform")


def test_aggregate_campaign_comparison() -> None:
    now = datetime(2026, 6, 1)
    records = [
        {"campaign_id": "C1", "campaign_name": "C1", "platform": "Google Ads",
         "impressions": 1000, "clicks": 50, "spend": 100.0,
         "conversions": 5, "revenue": 500.0, "date": now},
        {"campaign_id": "C1", "campaign_name": "C1", "platform": "Google Ads",
         "impressions": 2000, "clicks": 100, "spend": 200.0,
         "conversions": 10, "revenue": 1000.0, "date": now + timedelta(days=1)},
    ]
    comp = aggregate_campaign_comparison(records)
    assert len(comp) == 1
    c = comp[0]
    assert c["total_impressions"] == 3000
    assert c["total_spend"] == 300.0
    assert c["days_active"] == 2
    print("  PASSED  test_aggregate_campaign_comparison")


def test_calculate_trend() -> None:
    now = datetime(2026, 6, 15)
    records = []
    # Previous week (i=8..13): June 2-7, 6 days of spend=100
    for i in range(8, 14):
        records.append(
            {"campaign_id": "C1", "campaign_name": "C1", "platform": "Google Ads",
             "impressions": 1000, "clicks": 50, "spend": 100.0,
             "conversions": 5, "revenue": 500.0, "date": now - timedelta(days=i)},
        )
    # Current week (i=1..6): June 9-14, 6 days of spend=200
    for i in range(1, 7):
        records.append(
            {"campaign_id": "C1", "campaign_name": "C1", "platform": "Google Ads",
             "impressions": 2000, "clicks": 100, "spend": 200.0,
             "conversions": 10, "revenue": 1000.0, "date": now - timedelta(days=i)},
        )

    trend = calculate_trend(records, now - timedelta(days=7), period_days=7)
    # Current [June 8, June 15): June 9-14 (6 x spend=200) = 1200
    _assert_approx(trend["metrics"]["spend"]["current"], 1200.0)
    # Previous [June 1, June 8): June 2-7 (6 x spend=100) = 600
    _assert_approx(trend["metrics"]["spend"]["previous"], 600.0)
    # (1200 - 600) / 600 = 1.0 = 100%
    _assert_approx(trend["metrics"]["spend"]["change_pct"], 100.0, tol=0.1)
    print("  PASSED  test_calculate_trend")


def test_aggregate_channel_mix() -> None:
    now = datetime(2026, 6, 1)
    records = [
        {"campaign_id": "C1", "campaign_name": "C1", "platform": "Google Ads",
         "impressions": 1000, "clicks": 50, "spend": 100.0,
         "conversions": 5, "revenue": 500.0, "date": now},
        {"campaign_id": "C2", "campaign_name": "C2", "platform": "Meta Ads",
         "impressions": 2000, "clicks": 30, "spend": 60.0,
         "conversions": 3, "revenue": 300.0, "date": now},
        {"campaign_id": "C3", "campaign_name": "C3", "platform": "Google Ads",
         "impressions": 500, "clicks": 25, "spend": 50.0,
         "conversions": 2, "revenue": 200.0, "date": now},
    ]
    mix = aggregate_channel_mix(records)
    assert mix["total_spend"] == 210.0  # 100 + 60 + 50
    ga = [p for p in mix["spend_breakdown"] if p["platform"] == "Google Ads"][0]
    meta = [p for p in mix["spend_breakdown"] if p["platform"] == "Meta Ads"][0]
    assert ga["spend"] == 150.0
    assert meta["spend"] == 60.0
    _assert_approx(ga["share"], 150 / 210)
    print("  PASSED  test_aggregate_channel_mix")


# ---------------------------------------------------------------------------
# Run-all
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        test_safe_divide_normal,
        test_safe_divide_by_zero,
        test_safe_divide_zero_numerator,
        test_calculate_roas,
        test_calculate_roas_zero_spend,
        test_calculate_roi_positive,
        test_calculate_roi_negative,
        test_calculate_ctr,
        test_calculate_cpc,
        test_calculate_cpa,
        test_calculate_cac,
        test_calculate_cltv,
        test_calculate_romi,
        test_calculate_romi_negative,
        test_campaign_kpi_from_metrics,
        test_campaign_kpi_zero_metrics,
        test_google_ads_connector_campaigns,
        test_google_ads_connector_performance,
        test_meta_ads_connector,
        test_linkedin_ads_connector,
        test_tiktok_ads_connector,
        test_create_connector,
        test_fetch_all_platforms,
        test_performance_record_properties,
        test_campaign_config_daily_budget,
        test_campaign_config_single_day,
        test_calculate_summary_kpis,
        test_calculate_all_campaign_kpis,
        test_aggregate_daily_by_platform,
        test_aggregate_campaign_comparison,
        test_calculate_trend,
        test_aggregate_channel_mix,
    ]
    failures = 0
    for t in tests:
        try:
            t()
        except Exception as e:
            print(f"  FAILED  {t.__name__}: {e}")
            import traceback
            traceback.print_exc()
            failures += 1
    print(f"\n{'=' * 50}")
    if failures:
        print(f"  {failures} / {len(tests)} tests FAILED")
    else:
        print(f"  All {len(tests)} tests PASSED")
    print(f"{'=' * 50}")
