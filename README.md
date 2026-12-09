# SQL Reporting Layer and Data Quality Audit

Personal practice project on public data. Not client work, not employment.

Eight checks, run before any cleaning, on one month of NYC's 311 feed:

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

323,686 clean rows, no rows dropped. That's the result and it's worth saying plainly: this month of the feed had no duplicate ids, no missing created dates and no missing complaint types. The work here was flagging and normalising, not deleting. 22,006 rows (6.8%) carry at least one flag, and each one is named above.

## What that means for the report

The damage sits in the fields, not the row count. 16,704 requests are still open, 5,626 have no usable coordinates, 213 carry a close date before their created date, and 396 name no borough.

94.2% of clean requests were closed when I pulled the extract. Median resolution is 6.7 hours and the mean is 118.8 hours, which tells you what the distribution looks like without a chart: a long tail drags the mean up. 13,607 closed requests took more than 30 days.

Resolution time follows the complaint type much more than it follows the city as a whole. Illegal Parking is the most common type, 53,276 requests. Among types with 500+ requests, Food Establishment is slowest at a median of 1439 hours and Vendor Enforcement fastest at 0 hours.

Volume concentrates in Brooklyn, which files 105,719 of the clean rows.

Coordinates are good where they exist: 98.3% of clean rows carry usable ones, so a map built on this table is defensible. The other 1.7% should be shown as "no location" rather than plotted at zero.

## The extract

NYC 311 Service Requests, every request created between 1 and 30 September 2026: 323,686 of them, from <https://data.cityofnewyork.us/resource/erm2-nwe9>. I pulled 11 columns (`unique_key`, `created_date`, `closed_date`, `agency`, `complaint_type`, `descriptor`, `borough`, `status`, `latitude`, `longitude`, `incident_zip`) with a fixed filter so the numbers repeat. Published by the City of New York for public use.

The raw CSV is about 56 MB and isn't committed; `python fetch_data.py` re-pulls the same month. The feed is live, so a later pull will differ at the edges as records get edited and closed.

## How the layer is built

A row reaches the reporting table only if it has a unique request id, a created date inside the month, and a complaint type. Duplicates keep the first row by created date. Borough is trimmed and upper-cased, and "Unspecified" becomes null rather than pretending to be a place.

`resolution_hours` is created-to-closed in hours, and set to null when it's negative instead of dropping the row, so the request still counts in volume.

`queries.sql` holds the audit, the clean-table rule, the median resolution per complaint type (a window-function median, since SQLite has no `MEDIAN()`), and the borough and agency summaries. The pandas pipeline and the SQL are compared and the script fails on a mismatch. All 8 checks pass.

```bash
python fetch_data.py
python analysis.py
```

Python 3.10+ with pandas, numpy and matplotlib; the SQL runs on SQLite through the standard library. `analysis.py` writes the four charts, `dashboard.html` and this README from `outputs/metrics.json`. The dashboard shows the clean table only and opens offline, with borough and agency filters over the same aggregates. `explainer.md` is a 150-word walkthrough.

## Limits

One month, one city. September 2026 only, so seasonality, agency changes and year-on-year comparisons are out of scope.

The feed is live. Run `fetch_data.py` later and you get edited records: requests closed after my extract will now show a close date. The counts above belong to the extract described in `data/README.md`.

The cleaning rules are choices, not truths. Nulling a negative resolution rather than deleting the row is right for counting volume, but it is a choice, and it's written down so someone can argue with it.

Resolution hours aren't effort. A request can be closed administratively with no work done, and the feed carries no SLA, priority or outcome field.

No join to population or geography. Comparing boroughs by raw counts says nothing about rates per resident; that needs a second dataset.
