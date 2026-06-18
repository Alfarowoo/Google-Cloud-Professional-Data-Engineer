-- ============================================================================
-- Month-over-Month (MoM) Growth Comparison
-- ============================================================================
-- PURPOSE:
--   Track monthly business performance with growth rates. Provides
--   period-over-period comparison for revenue, orders, customers, and
--   profitability metrics.
--
-- BUSINESS VALUE:
--   • Monitor month-over-month revenue growth trends
--   • Detect seasonal patterns and anomalies
--   • Track customer acquisition velocity
--   • Identify margin compression or expansion trends
--
-- METHODOLOGY:
--   • LAG() window function to get previous month's values
--   • SAFE_DIVIDE to handle zero/negative denominators
--   • Percent change calculated as: (current - previous) / previous × 100
--
-- QUERY OPTIMIZATION:
--   • Pre-aggregate to monthly grain in CTE
--   • fact_sales partition pruning covers only needed months
--   • Single scan of fact table (no self-joins)
-- ============================================================================

WITH monthly_aggregate AS (
    SELECT
        -- Month identifier (YYYYMM as integer for sorting)
        EXTRACT(YEAR FROM d.full_date) * 100 + EXTRACT(MONTH FROM d.full_date) AS month_id,
        d.year,
        d.month,
        d.month_name,
        -- Volume
        COUNT(DISTINCT fs.order_id)                         AS total_orders,
        COUNT(DISTINCT fs.sale_id)                          AS total_line_items,
        SUM(fs.quantity)                                    AS total_units,
        COUNT(DISTINCT fs.customer_id)                      AS unique_customers,
        COUNT(DISTINCT fs.product_id)                       AS unique_products,
        -- Financial
        ROUND(SUM(fs.total_amount), 2)                      AS total_revenue,
        ROUND(SUM(fs.cost_amount), 2)                       AS total_cogs,
        ROUND(SUM(fs.profit_amount), 2)                     AS total_profit,
        ROUND(AVG(fs.discount), 4)                          AS avg_discount,
        -- Channel breakdown
        COUNTIF(fs.channel = 'online')                      AS online_orders,
        COUNTIF(fs.channel = 'store')                       AS store_orders,
        COUNTIF(fs.channel = 'partner')                     AS partner_orders,
        -- Status breakdown
        COUNTIF(fs.order_status = 'returned')               AS returned_orders,
        COUNTIF(fs.order_status = 'cancelled')              AS cancelled_orders
    FROM `your_project.your_dataset.fact_sales` AS fs
    INNER JOIN `your_project.your_dataset.dim_date` AS d
        ON fs.date_id = d.date_id
    WHERE fs.date_id BETWEEN 20240101 AND 20251231
    GROUP BY month_id, d.year, d.month, d.month_name
)
SELECT
    month_id,
    year,
    month,
    month_name,
    -- Volume
    total_orders,
    LAG(total_orders) OVER (ORDER BY month_id) AS prev_month_orders,
    ROUND(
        SAFE_DIVIDE(
            total_orders - LAG(total_orders) OVER (ORDER BY month_id),
            LAG(total_orders) OVER (ORDER BY month_id)
        ) * 100, 2
    ) AS orders_growth_pct,
    -- Revenue
    total_revenue,
    LAG(total_revenue) OVER (ORDER BY month_id) AS prev_month_revenue,
    ROUND(
        SAFE_DIVIDE(
            total_revenue - LAG(total_revenue) OVER (ORDER BY month_id),
            LAG(total_revenue) OVER (ORDER BY month_id)
        ) * 100, 2
    ) AS revenue_growth_pct,
    -- Profit
    total_profit,
    ROUND(
        SAFE_DIVIDE(total_profit, total_revenue) * 100, 2
    ) AS profit_margin_pct,
    LAG(total_profit) OVER (ORDER BY month_id) AS prev_month_profit,
    ROUND(
        SAFE_DIVIDE(
            total_profit - LAG(total_profit) OVER (ORDER BY month_id),
            LAG(total_profit) OVER (ORDER BY month_id)
        ) * 100, 2
    ) AS profit_growth_pct,
    -- Customers
    unique_customers,
    ROUND(
        SAFE_DIVIDE(total_revenue, unique_customers), 2
    ) AS revenue_per_customer,
    -- Quality
    ROUND(
        SAFE_DIVIDE(returned_orders, total_orders) * 100, 2
    ) AS return_rate_pct,
    ROUND(
        SAFE_DIVIDE(cancelled_orders, total_orders) * 100, 2
    ) AS cancellation_rate_pct,
    avg_discount,
    -- Revenue per order (AOV)
    ROUND(
        SAFE_DIVIDE(total_revenue, total_orders), 2
    ) AS avg_order_value,
    -- Year-over-Year (same month previous year)
    ROUND(
        SAFE_DIVIDE(
            total_revenue - LAG(total_revenue, 12) OVER (ORDER BY month_id),
            LAG(total_revenue, 12) OVER (ORDER BY month_id)
        ) * 100, 2
    ) AS revenue_yoy_growth_pct
FROM monthly_aggregate
ORDER BY month_id DESC;

-- ============================================================================
-- Cost Analysis:
--   Single scan of fact_sales (24 months) + dim_date.
--   Partition pruning to ~730 partitions → ~30 MB scanned.
--   dim_date: negligible.
--   Window functions are computed in memory (no additional I/O).
--   Total: ~30 MB, ~$0.00015/query.
-- ============================================================================
