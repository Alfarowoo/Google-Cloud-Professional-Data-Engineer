-- ============================================================================
-- dim_date — Date Dimension
-- ============================================================================
-- DESIGN DECISIONS:
--   • date_id as INT (YYYYMMDD): Enables efficient PK/FK joins without
--     date-to-int casting. Matches BigQuery's preference for integer partitioning.
--   • PARTITION BY date_id: Enables partition pruning on all fact queries
--     that filter by date range. Each partition = 1 day.
--   • No CLUSTER BY needed: Date dimension is small (4K rows for 10 years)
--     and almost always accessed via equality on date_id.
--   • DECLARE + WHILE loop: BigQuery scripting supports procedural logic
--     for populating the date dimension in a single script.
--   • 10 year range (2020–2030): Covers historical and near-future data
--     for a mature DW. Extend by adjusting the loop's end condition.
-- ============================================================================

CREATE OR REPLACE TABLE `your_project.your_dataset.dim_date`
(
    date_id         INT64       NOT NULL,  -- Format: YYYYMMDD (surrogate PK)
    full_date       DATE        NOT NULL,
    year            INT64       NOT NULL,
    quarter         INT64       NOT NULL,  -- 1–4
    month           INT64       NOT NULL,  -- 1–12
    month_name      STRING      NOT NULL,  -- January, February, …
    week            INT64       NOT NULL,  -- ISO week number (1–53)
    day_of_week     INT64       NOT NULL,  -- 1=Monday, 7=Sunday
    day_name        STRING      NOT NULL,  -- Monday, Tuesday, …
    is_weekend      BOOL        NOT NULL,
    is_holiday      BOOL        NOT NULL   -- Stretch: join to holiday table
)
PARTITION BY date_id
OPTIONS (
    description = "Date dimension — 10 years (2020-01-01 to 2030-12-31)"
);

-- ============================================================================
-- Populate dim_date with 10 years of dates
-- ============================================================================
DECLARE start_date DATE DEFAULT '2020-01-01';
DECLARE end_date   DATE DEFAULT '2030-12-31';
DECLARE curr_date  DATE DEFAULT start_date;

WHILE curr_date <= end_date DO
    INSERT INTO `your_project.your_dataset.dim_date`
    (
        date_id, full_date, year, quarter, month, month_name,
        week, day_of_week, day_name, is_weekend, is_holiday
    )
    VALUES
    (
        CAST(FORMAT_DATE('%Y%m%d', curr_date) AS INT64),  -- date_id
        curr_date,
        EXTRACT(YEAR FROM curr_date),
        EXTRACT(QUARTER FROM curr_date),
        EXTRACT(MONTH FROM curr_date),
        FORMAT_DATE('%B', curr_date),                      -- month_name (full)
        EXTRACT(ISOWEEK FROM curr_date),                   -- week (ISO)
        EXTRACT(DAYOFWEEK FROM curr_date),                 -- 1=Sunday ... 7=Saturday
        FORMAT_DATE('%A', curr_date),                      -- day_name (full)
        -- is_weekend: TRUE if day_of_week is Saturday (7) or Sunday (1)
        EXTRACT(DAYOFWEEK FROM curr_date) IN (1, 7),
        FALSE                                               -- is_holiday (default)
    );

    SET curr_date = DATE_ADD(curr_date, INTERVAL 1 DAY);
END WHILE;

-- --------------------------------------------------------------------------
-- Cost Analysis
-- --------------------------------------------------------------------------
-- Full scan of dim_date: ~4 KB per 4,000 rows (negligible).
-- This table is always accessed via date_id equality or small range scans,
-- so even a full table scan costs fractions of a cent.
-- Query estimate: SELECT * FROM dim_date WHERE date_id = 20250101 → 0 bytes (pruned).
-- ============================================================================
