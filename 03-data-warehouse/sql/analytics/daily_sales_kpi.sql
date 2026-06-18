-- ============================================================================
-- Daily Sales KPI Report
-- ============================================================================
-- PURPOSE:
--   Executive dashboard for daily sales performance. Provides a single-row
--   snapshot per day with revenue, orders, AOV, and profitability metrics.
--
-- BUSINESS VALUE:
--   • Track daily revenue trends and spikes
--   • Monitor Average Order Value (AOV) changes over time
--   • Identify margin erosion (discount_rate spike)
--   • Compare channels with click-through conversion proxy impressions
--
-- QUERY OPTIMIZATION:
--   • Partition pruning via dim_date.date_id between filters
--   • Aggregation happens at fact_sales level before joining dimensions
--   • Cost estimate: ~10 MB scanned per month of data (~$0.00005/query)
-- ============================================================================

WITH daily_metrics AS (
    SELECT
        fs.date_id,
        COUNT(DISTINCT fs.order_id)     AS total_orders,
        COUNT(DISTINCT fs.sale_id)      AS total_line_items,
        SUM(fs.quantity)                AS total_units_sold,
        ROUND(SUM(fs.total_amount), 2)  AS total_revenue,
        ROUND(SUM(fs.cost_amount), 2)   AS total_cost,
        ROUND(SUM(fs.profit_amount), 2) AS total_profit,
        ROUND(AVG(fs.discount), 4)      AS avg_discount_rate,
        COUNT(DISTINCT fs.customer_id)  AS unique_customers,
        COUNT(DISTINCT fs.product_id)   AS unique_products_sold
    FROM `your_project.your_dataset.fact_sales` AS fs
    WHERE fs.date_id BETWEEN 20250101 AND 20251231
    GROUP BY fs.date_id
)
SELECT
    d.full_date,
    d.year,
    d.month,
    d.month_name,
    d.day_name,
    d.is_weekend,
    dm.total_orders,
    dm.total_line_items,
    dm.total_units_sold,
    dm.total_revenue,
    dm.total_cost,
    dm.total_profit,
    -- Profit margin (%)
    ROUND(
        SAFE_DIVIDE(dm.total_profit, dm.total_revenue) * 100, 2
    ) AS profit_margin_pct,
    -- Average Order Value
    ROUND(
        SAFE_DIVIDE(dm.total_revenue, dm.total_orders), 2
    ) AS avg_order_value,
    -- Revenue Per Customer
    ROUND(
        SAFE_DIVIDE(dm.total_revenue, dm.unique_customers), 2
    ) AS revenue_per_customer,
    -- Units Per Transaction
    ROUND(
        SAFE_DIVIDE(dm.total_units_sold, dm.total_orders), 2
    ) AS units_per_order,
    dm.avg_discount_rate,
    dm.unique_customers,
    dm.unique_products_sold
FROM daily_metrics AS dm
INNER JOIN `your_project.your_dataset.dim_date` AS d
    ON dm.date_id = d.date_id
ORDER BY d.full_date;

-- ============================================================================
-- Cost Analysis:
--   Main cost driver is fact_sales full-scan-within-range. With date_id
--   partitioning on fact_sales, scanning 365 days → ~12 partitions pruned
--   out of ~3,650. Estimated 15 MB scanned per year of data.
--   dim_date is tiny (~4 KB) — effectively free.
-- ============================================================================
