-- NYC 311: data-quality audit and reporting layer.
-- Run by analysis.py against a SQLite copy of the raw CSV; every result is
-- checked against the pandas output in the same script.
--
-- Clean rules (used by every query below that says "clean"):
--   * one row per unique_key (the first by created_date wins);
--   * created_date present and inside the extract month;
--   * complaint_type present.

-- @query: duplicates
SELECT COUNT(*) AS raw_rows,
       COUNT(DISTINCT unique_key) AS distinct_keys,
       COUNT(*) - COUNT(DISTINCT unique_key) AS duplicate_rows
FROM raw_requests;

-- @query: dq_checks
SELECT
  SUM(CASE WHEN created_date IS NULL OR created_date = '' THEN 1 ELSE 0 END) AS missing_created_date,
  SUM(CASE WHEN closed_date IS NULL OR closed_date = '' THEN 1 ELSE 0 END) AS missing_closed_date,
  SUM(CASE WHEN closed_date IS NOT NULL AND closed_date <> ''
            AND julianday(closed_date) < julianday(created_date) THEN 1 ELSE 0 END) AS closed_before_created,
  SUM(CASE WHEN borough IS NULL OR borough = '' OR borough = 'Unspecified' THEN 1 ELSE 0 END) AS borough_unspecified,
  SUM(CASE WHEN complaint_type IS NULL OR complaint_type = '' THEN 1 ELSE 0 END) AS missing_complaint_type,
  SUM(CASE WHEN latitude IS NULL OR longitude IS NULL
            OR CAST(latitude AS REAL) = 0
            OR CAST(latitude AS REAL) NOT BETWEEN 40.4 AND 41.0
            OR CAST(longitude AS REAL) NOT BETWEEN -74.3 AND -73.7 THEN 1 ELSE 0 END) AS invalid_coordinates
FROM raw_requests;

-- @query: clean_rows
WITH dedup AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY unique_key ORDER BY created_date) AS rn
  FROM raw_requests
)
SELECT COUNT(*) AS clean_rows
FROM dedup
WHERE rn = 1
  AND created_date IS NOT NULL AND created_date <> ''
  AND julianday(created_date) >= julianday('2026-09-01')
  AND julianday(created_date) <  julianday('2026-10-01')
  AND complaint_type IS NOT NULL AND complaint_type <> '';

-- @query: resolution_by_type
-- Median resolution hours per complaint type, computed with a window function
-- because SQLite has no MEDIAN(): average the middle one or two rows.
WITH dedup AS (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY unique_key ORDER BY created_date) AS rn
  FROM raw_requests
),
clean AS (
  SELECT * FROM dedup
  WHERE rn = 1
    AND created_date IS NOT NULL AND created_date <> ''
    AND julianday(created_date) >= julianday('2026-09-01')
    AND julianday(created_date) <  julianday('2026-10-01')
    AND complaint_type IS NOT NULL AND complaint_type <> ''
),
resolved AS (
  SELECT complaint_type,
         (julianday(closed_date) - julianday(created_date)) * 24.0 AS hours
  FROM clean
  WHERE closed_date IS NOT NULL AND closed_date <> ''
    AND julianday(closed_date) >= julianday(created_date)
),
ranked AS (
  SELECT complaint_type, hours,
         ROW_NUMBER() OVER (PARTITION BY complaint_type ORDER BY hours) AS rn,
         COUNT(*) OVER (PARTITION BY complaint_type) AS c
  FROM resolved
)
SELECT complaint_type,
       MAX(c) AS closed_requests,
       ROUND(AVG(hours), 2) AS median_hours
FROM ranked
WHERE rn IN ((c + 1) / 2, (c + 2) / 2)
GROUP BY complaint_type
ORDER BY closed_requests DESC
LIMIT 20;

-- @query: by_borough
SELECT COALESCE(NULLIF(borough, 'Unspecified'), 'Unspecified') AS borough,
       COUNT(*) AS requests
FROM raw_requests
GROUP BY 1
ORDER BY requests DESC;

-- @query: by_agency
SELECT agency,
       COUNT(*) AS requests,
       SUM(CASE WHEN status = 'Closed' THEN 1 ELSE 0 END) AS closed_requests
FROM raw_requests
GROUP BY agency
ORDER BY requests DESC
LIMIT 15;
