-- ============================================================================
-- sp_merge_dim_customer — SCD Type 2 Upsert Procedure
-- ============================================================================
-- DESCRIPTION:
--   Merges incoming customer records into dim_customer using SCD Type 2 logic.
--   If a customer's tracked attributes have changed, the current row is
--   expired (valid_to = NOW(), is_current = FALSE) and a new version is inserted.
--   If nothing changed, the existing row is untouched.
--
-- TRACKED ATTRIBUTES:
--   Changes to name, email, tier, region_id, or is_active trigger a new version.
--   Changes to non-tracked attributes (e.g., signup_date) do NOT create a new row.
--
-- USAGE:
--   CALL `your_project.your_dataset.sp_merge_dim_customer`();
--   Before calling, stage new/updated records in a staging table named
--   `stg_customer` with the same columns as dim_customer (minus SCD columns).
--
-- BIGQUOTES NOTES:
--   • BigQuery MERGE does NOT support multiple WHEN MATCHED THEN UPDATE clauses.
--     We work around this by using INSERT for new versions and UPDATE for expiry.
--   • The MERGE target vs source relationship: source drives which rows to
--     insert or update.
-- ============================================================================

CREATE OR REPLACE PROCEDURE `your_project.your_dataset.sp_merge_dim_customer`()
BEGIN
    /*
     * Step 1: Expire current rows that have changed.
     * For every customer in the staging table whose tracked attributes differ
     * from the CURRENT active row, mark the current row as expired.
     */
    UPDATE `your_project.your_dataset.dim_customer` AS target
    SET
        target.valid_to   = CURRENT_TIMESTAMP(),
        target.is_current = FALSE
    WHERE target.is_current = TRUE
      AND EXISTS (
        SELECT 1
        FROM `your_project.your_dataset.stg_customer` AS source
        WHERE source.customer_id = target.customer_id
          AND (
                source.name       != target.name
            OR  source.email      != target.email
            OR  source.tier       != target.tier
            OR  source.region_id  != target.region_id
            OR  source.is_active  != target.is_active
          )
      );

    /*
     * Step 2: Insert new versions.
     * For every staging row that either:
     *   (a) is a new customer (no existing row at all), OR
     *   (b) has changed tracked attributes (we just expired the old row)
     * ...insert a new row with version = previous_max + 1.
     *
     * We use a LEFT JOIN + WHERE isnull or changed pattern because
     * BigQuery MERGE limitations make this cleaner as a INSERT … SELECT.
     */
    INSERT INTO `your_project.your_dataset.dim_customer`
    (
        customer_sk,
        customer_id,
        name,
        email,
        tier,
        region_id,
        signup_date,
        is_active,
        valid_from,
        valid_to,
        is_current,
        version
    )
    SELECT
        -- Generate surrogate key: max existing SK + row_number (safe for batch)
        COALESCE(max_sk.max_sk, 0) + ROW_NUMBER() OVER (ORDER BY source.customer_id),
        source.customer_id,
        source.name,
        source.email,
        source.tier,
        source.region_id,
        source.signup_date,
        source.is_active,
        CURRENT_TIMESTAMP(),     -- valid_from
        NULL,                    -- valid_to (current version)
        TRUE,                    -- is_current
        COALESCE(prev.version, 0) + 1  -- version increment
    FROM `your_project.your_dataset.stg_customer` AS source
    LEFT JOIN `your_project.your_dataset.dim_customer` AS prev
        ON source.customer_id = prev.customer_id
        AND prev.is_current = FALSE
    CROSS JOIN (
        SELECT MAX(customer_sk) AS max_sk
        FROM `your_project.your_dataset.dim_customer`
    ) AS max_sk
    WHERE TRUE
      -- Condition A: completely new customer
      AND NOT EXISTS (
          SELECT 1
          FROM `your_project.your_dataset.dim_customer` AS existing
          WHERE existing.customer_id = source.customer_id
      )
      -- Condition B: customer exists but changed (current row was just expired)
      OR EXISTS (
          SELECT 1
          FROM `your_project.your_dataset.dim_customer` AS expired
          WHERE expired.customer_id = source.customer_id
            AND expired.is_current = FALSE
            AND expired.valid_to = CURRENT_TIMESTAMP()
      );

    /*
     * Step 3: Log the merge execution.
     */
    INSERT INTO `your_project.your_dataset.audit_scd_merge`
    (merge_ts, rows_affected, source_table)
    VALUES
    (CURRENT_TIMESTAMP(), @@row_count, 'stg_customer');

END;

-- ============================================================================
-- Supporting DDL: Audit table for SCD merge tracking
-- ============================================================================
-- Run this separately to create the audit log table:
--
-- CREATE TABLE IF NOT EXISTS `your_project.your_dataset.audit_scd_merge`
-- (
--     audit_id      INT64 NOT NULL GENERATED BY DEFAULT AS IDENTITY,
--     merge_ts      TIMESTAMP NOT NULL,
--     rows_affected INT64 NOT NULL,
--     source_table  STRING NOT NULL
-- );
-- ============================================================================

-- ============================================================================
-- Usage Example
-- ============================================================================
-- -- 1. Load new/updated customer data into staging:
-- CREATE OR REPLACE TABLE `your_project.your_dataset.stg_customer` AS
-- SELECT * FROM `your_project.your_dataset.dim_customer` WHERE FALSE;  -- empty copy
--
-- -- 2. Insert or load data into stg_customer (from API, file, etc.)
-- INSERT INTO `your_project.your_dataset.stg_customer` (...) VALUES (...);
--
-- -- 3. Run the merge:
-- CALL `your_project.your_dataset.sp_merge_dim_customer`();
--
-- -- 4. Verify:
-- SELECT customer_id, version, is_current, valid_from, valid_to
-- FROM `your_project.your_dataset.dim_customer`
-- WHERE customer_id = 42
-- ORDER BY version;
-- ============================================================================
