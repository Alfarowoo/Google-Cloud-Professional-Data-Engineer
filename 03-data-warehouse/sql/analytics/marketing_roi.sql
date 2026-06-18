-- ============================================================================
-- Marketing ROI Analysis
-- ============================================================================
-- PURPOSE:
--   Calculate marketing ROI across campaigns, types, and channels.
--   Provides both top-level and drill-down metrics for marketing
--   effectiveness and budget allocation decisions.
--
-- BUSINESS VALUE:
--   • Compare ROI across campaign types (acquisition vs. retention vs. brand)
--   • Calculate Cost Per Acquisition (CPA) and Return On Ad Spend (ROAS)
--   • Identify underperforming campaigns for budget reallocation
--   • Compare channel efficiency (Google Ads vs. Meta vs. LinkedIn vs. TikTok)
--
-- METRICS DEFINED:
--   • ROAS = Revenue Attributed / Spend (× 100 for percentage)
--   • CPA  = Spend / Conversions (cost per conversion)
--   • CPM  = (Spend / Impressions) × 1,000
--   • CTR  = Clicks / Impressions (× 100 for percentage)
--   • Conversion Rate = Conversions / Clicks (× 100 for percentage)
--
-- QUERY OPTIMIZATION:
--   • fact_marketing clustered by source, campaign_id → efficient GROUP BY
--   • Partition pruning on date_id
--   • dim_campaign clustered by campaign_type, channel
-- ============================================================================

WITH campaign_performance AS (
    SELECT
        fm.campaign_id,
        fm.source,
        SUM(fm.impressions)             AS total_impressions,
        SUM(fm.clicks)                  AS total_clicks,
        ROUND(SUM(fm.spend), 2)         AS total_spend,
        SUM(fm.conversions)             AS total_conversions,
        ROUND(SUM(fm.revenue_attributed), 2) AS total_attributed_revenue,
        COUNT(DISTINCT fm.date_id)      AS active_days
    FROM `your_project.your_dataset.fact_marketing` AS fm
    WHERE fm.date_id BETWEEN 20250101 AND 20251231
    GROUP BY fm.campaign_id, fm.source
)
SELECT
    c.campaign_name,
    c.campaign_type,
    c.channel            AS campaign_channel,
    cp.source            AS ad_platform,
    c.budget,
    cp.total_spend,
    ROUND(
        SAFE_DIVIDE(cp.total_spend, c.budget) * 100, 1
    ) AS budget_utilization_pct,
    -- Volume metrics
    cp.total_impressions,
    cp.total_clicks,
    cp.total_conversions,
    -- Efficiency metrics
    ROUND(
        SAFE_DIVIDE(cp.total_clicks, cp.total_impressions) * 100, 4
    ) AS ctr_pct,
    ROUND(
        SAFE_DIVIDE(cp.total_conversions, cp.total_clicks) * 100, 4
    ) AS conversion_rate_pct,
    -- Cost metrics
    ROUND(
        SAFE_DIVIDE(cp.total_spend, cp.total_impressions) * 1000, 4
    ) AS cpm,
    ROUND(
        SAFE_DIVIDE(cp.total_spend, NULLIF(cp.total_conversions, 0)), 2
    ) AS cpa,
    -- Revenue and ROI
    ROUND(cp.total_attributed_revenue, 2) AS attributed_revenue,
    ROUND(
        SAFE_DIVIDE(cp.total_attributed_revenue, NULLIF(cp.total_spend, 0)), 2
    ) AS roas,
    -- ROI = (Revenue - Spend) / Spend × 100
    ROUND(
        SAFE_DIVIDE(
            cp.total_attributed_revenue - cp.total_spend,
            NULLIF(cp.total_spend, 0)
        ) * 100, 2
    ) AS roi_pct,
    cp.active_days,
    c.is_active
FROM campaign_performance AS cp
INNER JOIN `your_project.your_dataset.dim_campaign` AS c
    ON cp.campaign_id = c.campaign_id
ORDER BY roi_pct DESC, total_spend DESC;

-- ============================================================================
-- Cost Analysis:
--   fact_marketing: ~10 MB per year (partitioned by date_id)
--   dim_campaign: <100 KB (negligible)
--   Source-level clustering yields ~40% block elimination for channel comparisons
--   Total: ~6–10 MB, ~$0.00005/query
-- ============================================================================
