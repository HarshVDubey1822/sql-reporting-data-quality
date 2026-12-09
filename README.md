# SQL Reporting Layer and Data Quality Audit

**Personal practice project on public data.** Not client work and not employment. This is the work a BI analyst does before any dashboard: take an operational feed that nobody controls, prove how dirty it is, write down every cleaning rule, and publish a reporting table that someone can trust.

## Problem

NYC's 311 feed is real operational data: citizens file requests, agencies close them, and the record is edited along the way. Loaded straight into a dashboard it produces wrong numbers: duplicate request ids inflate counts, close dates before creation dates produce negative resolution times, missing boroughs disappear from maps, and invalid coordinates silently break geography. The question: how much of the feed is unusable, what exactly is wrong with it, and what does a defensible reporting layer look like?

## Data

- **Dataset:** NYC 311 Service Requests, all 323,686 requests created between 1 and 30 September 2026.
- **Source:** <https://data.cityofnewyork.us/resource/erm2-nwe9>, NYC Open Data.
- **Extract:** 11 columns (`unique_key`, `created_date`, `closed_date`, `agency`, `complaint_type`, `descriptor`, `borough`, `status`, `latitude`, `longitude`, `incident_zip`), pulled with a fixed filter so the numbers repeat.
- **Licence:** NYC Open Data, published by the City of New York for public use.

The raw CSV (about 56 MB) is not committed. `python fetch_data.py` re-pulls the same month. The feed is live, so a later pull will differ slightly: records get edited and closed after the fact.

## Approach

1. **Profile before cleaning.** Eight checks run against the raw extract, each counted and reported: duplicate request ids, missing created date, created date outside the month, missing close date, close date before created date, borough missing or "Unspecified", missing complaint type, coordinates missing or outside New York's bounding box.
2. **Write the rules down.** A row reaches the reporting table only if it has a unique request id, a created date inside the month, and a complaint type. Duplicates keep the first row by created date. Borough is trimmed and upper-cased, and "Unspecified" becomes null instead of pretending to be a place. In this extract the row rules removed nothing, which is why the report says so plainly instead of claiming a cleaning triumph.
3. **Derive, do not overwrite.** `resolution_hours` is created-to-closed in hours, and set to null when it is negative rather than deleted, so the row still counts in volume.
4. **Build the reporting layer in SQL.** `queries.sql` holds the audit, the clean-table rule, the median resolution per complaint type (a window-function median, because SQLite has no `MEDIAN()`), and the borough and agency summaries.
5. **Check the SQL against the pandas pipeline.** The script fails if the two disagree; all 8 checks pass.

## Data-quality checklist

| Check | Rows affected | Share of extract | What the rule does |
| --- | --- | --- | --- |
| Missing close date | 16,704 | 5.2% | Kept, counted as open, excluded from resolution time |
| Missing or invalid coordinates | 5,626 | 1.7% | Kept, flagged, excluded from any map |
| Borough missing or "Unspecified" | 396 | 0.1% | Set to null, reported as "Not given" |
| Close date before created date | 213 | 0.1% | Resolution set to null, row kept |
| Duplicate request id | 0 | 0.0% | Dropped, first row by created date kept |
| Created date outside the month | 0 | 0.0% | Dropped |
| Missing created date | 0 | 0.0% | Dropped |
| Missing complaint type | 0 | 0.0% | Dropped |

**Result: 323,686 clean rows and no rows dropped.** This extract had no duplicate ids, no missing created dates and no missing complaint types, so the cleaning work is flagging and normalising rather than deleting: 22,006 rows (6.8%) carry at least one flag, and each flag is named in the table above.

## Findings

- **Nothing is deleted, and that is a finding in itself.** 323,686 of 323,686 rows pass every rule; 22,006 rows (6.8%) need a flag instead. The damage is in the fields, not the row count: 16,704 requests are still open, 5,626 have no usable coordinates, 213 carry an impossible close date and 396 name no borough.
- **94.2% of clean requests are closed** at the time of the extract. Median resolution is 6.7 hours, mean 118.8 hours, so the average is dragged up by a long tail: 13,607 closed requests took more than 30 days.
- **Resolution time depends on the complaint type, not on the city as a whole.** Illegal Parking is the most common type with 53,276 requests. Among types with 500+ requests, Food Establishment is slowest at a median of 1439 hours, Vendor Enforcement fastest at 0 hours.
- **Volume is concentrated.** Brooklyn files the most requests, 105,719 of the clean rows.
- **Coordinate quality is good where it exists:** 98.3% of clean rows carry usable coordinates, so a map built from this table is defensible, and 1.7% of rows should be shown as "no location" rather than plotted.

## Limits

- **One month, one city.** September 2026 only. Seasonality, agency changes and year-on-year comparisons are out of scope.
- **Live feed.** Re-running `fetch_data.py` later returns edited records: requests closed after the extract will now show a close date. The counts in this README belong to the extract described in `data/README.md`.
- **Cleaning rules are choices, not truths.** Setting a negative resolution to null rather than deleting the row is right for counting volume, but it is a choice; the rules are written down so they can be argued with.
- **Resolution hours are not effort.** A request can be closed administratively without work being done, and the feed has no SLA, priority or outcome field.
- **No join to population or geography.** Comparing boroughs by raw counts says nothing about rates per resident, which would need a second dataset.

## Files

| File | What it is |
| --- | --- |
| `fetch_data.py` | Re-pulls the September 2026 extract and prints its SHA-256 |
| `analysis.py` | Profiles the feed, applies the rules, draws the charts, builds the dashboard and writes this README |
| `queries.sql` | The six SQL queries: audit, clean-row rule, median resolution, borough and agency summaries |
| `charts/01-data-quality-checks.png`, `02-field-completeness.png`, `03-median-resolution-by-complaint-type.png`, `04-daily-volume-by-borough.png` | The four static charts |
| `dashboard.html` | Self-contained interactive dashboard (Chart.js embedded, works offline) |
| `outputs/metrics.json` | Every number in this README, machine-readable |
| `explainer.md` | 150-word spoken walkthrough for an interview |

## Reproduce

```bash
python fetch_data.py
python analysis.py
```

Python 3.10+ with pandas, numpy and matplotlib; the SQL runs on SQLite through the standard library. `analysis.py` stops with an assertion error if the SQL and pandas numbers disagree.

## Dashboard

`dashboard.html` embeds Chart.js and opens with no network. It shows the clean table only: the borough and agency filters recompute the tiles and charts from the same aggregates as `outputs/metrics.json`.
