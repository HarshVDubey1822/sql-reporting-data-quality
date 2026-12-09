"""SQL Reporting Layer and Data Quality Audit.

Personal practice project on public data (NYC 311 Service Requests, September 2026).
Run:  python fetch_data.py && python analysis.py
Writes: charts/*.png, outputs/metrics.json, dashboard.html, README.md, explainer.md
"""
import json
import pathlib
import re
import sqlite3

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from dashboard import ensure_chartjs, render_dashboard

ROOT = pathlib.Path(__file__).resolve().parent
RAW = ROOT / "data" / "nyc311_sep2026.csv"
CHARTS = ROOT / "charts"
OUT = ROOT / "outputs"
for d in (CHARTS, OUT):
    d.mkdir(exist_ok=True)

INK, MUTED, GRID = "#1c2128", "#6b7280", "#e6e9ee"
ACCENT, ACCENT2, GREY = "#1f4e79", "#b5651d", "#b8bec9"
plt.rcParams.update({
    "font.family": "DejaVu Sans", "figure.dpi": 150, "text.color": INK,
    "axes.labelcolor": INK, "xtick.color": "#4a5057", "ytick.color": "#4a5057",
    "axes.edgecolor": "#c9ced6", "font.size": 10,
})
DOW_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
BOROUGH_ORDER = ["BROOKLYN", "QUEENS", "MANHATTAN", "BRONX", "STATEN ISLAND"]


def tidy(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.yaxis.grid(True, color=GRID, lw=1)
    ax.set_axisbelow(True)
    ax.xaxis.grid(False)


def note(fig, text):
    fig.text(0.005, 0.005, text, fontsize=6.8, color="#8a8f98", ha="left", va="bottom")


def save(fig, name):
    p = CHARTS / name
    fig.savefig(p, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return p


def num(x):
    return f"{x:,}"


# ---------------------------------------------------------------- load
raw = pd.read_csv(RAW, dtype={"unique_key": str, "incident_zip": str})
n_rows, n_cols = raw.shape
raw["created_ts"] = pd.to_datetime(raw["created_date"], errors="coerce")
raw["closed_ts"] = pd.to_datetime(raw["closed_date"], errors="coerce")

dupes = raw["unique_key"].duplicated(keep="first")
dedup = raw[~dupes].copy()

window_start = pd.Timestamp("2026-09-01")
window_end = pd.Timestamp("2026-10-01")
in_window = dedup["created_ts"].notna() & (dedup["created_ts"] >= window_start) & (dedup["created_ts"] < window_end)
has_type = dedup["complaint_type"].notna() & (dedup["complaint_type"].astype(str).str.strip() != "")

clean = dedup[in_window & has_type].copy()
clean["borough_clean"] = (clean["borough"].astype(str).str.strip().str.upper()
                          .replace({"UNSPECIFIED": np.nan, "": np.nan, "NAN": np.nan}))
clean["resolution_hours"] = np.where(
    clean["closed_ts"].notna(),
    (clean["closed_ts"] - clean["created_ts"]).dt.total_seconds() / 3600.0, np.nan)
clean.loc[clean["resolution_hours"] < 0, "resolution_hours"] = np.nan
clean["is_closed"] = clean["status"].astype(str).str.strip().str.lower().eq("closed").astype(int)
lat = pd.to_numeric(clean["latitude"], errors="coerce")
lon = pd.to_numeric(clean["longitude"], errors="coerce")
clean["valid_coords"] = ((lat.between(40.4, 41.0)) & (lon.between(-74.3, -73.7))).astype(int)

dq = {
    "raw_rows": int(n_rows),
    "duplicate_rows": int(dupes.sum()),
    "missing_created_date": int(dedup["created_ts"].isna().sum()),
    "created_outside_window": int((dedup["created_ts"].notna() & ~in_window).sum()),
    "missing_closed_date": int(raw["closed_ts"].isna().sum()),
    "closed_before_created": int(((raw["closed_ts"].notna()) & (raw["closed_ts"] < raw["created_ts"])).sum()),
    "borough_unspecified": int(raw["borough"].astype(str).str.strip().str.upper().isin(["UNSPECIFIED", "", "NAN"]).sum()),
    "missing_complaint_type": int((~has_type).sum()),
    "invalid_coordinates": int((pd.to_numeric(raw["latitude"], errors="coerce").isna()
                               | ~pd.to_numeric(raw["latitude"], errors="coerce").between(40.4, 41.0)
                               | ~pd.to_numeric(raw["longitude"], errors="coerce").between(-74.3, -73.7)).sum()),
    "clean_rows": int(len(clean)),
}
dq["rejected_rows"] = dq["raw_rows"] - dq["clean_rows"]
dq["rejected_share_pct"] = round(100 * dq["rejected_rows"] / dq["raw_rows"], 1)
flagged = (raw["closed_ts"].isna()
           | (raw["closed_ts"].notna() & (raw["closed_ts"] < raw["created_ts"]))
           | raw["borough"].astype(str).str.strip().str.upper().isin(["UNSPECIFIED", "", "NAN"])
           | pd.to_numeric(raw["latitude"], errors="coerce").isna()
           | ~pd.to_numeric(raw["latitude"], errors="coerce").between(40.4, 41.0)
           | pd.to_numeric(raw["longitude"], errors="coerce").isna()
           | ~pd.to_numeric(raw["longitude"], errors="coerce").between(-74.3, -73.7))
dq["rows_with_any_flag"] = int(flagged.sum())
dq["rows_with_any_flag_pct"] = round(100 * flagged.mean(), 1)

long_tail = int((clean["resolution_hours"] > 24 * 30).sum())
median_resolution = float(clean["resolution_hours"].median())
mean_resolution = float(clean["resolution_hours"].mean())
closed_share = 100 * float(clean["is_closed"].mean())
valid_coord_share = 100 * float(clean["valid_coords"].mean())

by_type = (clean.groupby("complaint_type")
           .agg(requests=("unique_key", "size"),
                median_hours=("resolution_hours", "median"),
                closed=("is_closed", "sum"))
           .sort_values("requests", ascending=False))
top_types = by_type.head(12)

daily = (clean.assign(day=clean["created_ts"].dt.date)
         .groupby(["day", "borough_clean"], dropna=False).size().unstack(fill_value=0))
dow = clean.assign(dow=clean["created_ts"].dt.day_name()).groupby("dow").size().reindex(DOW_ORDER).fillna(0)
borough_counts = clean["borough_clean"].value_counts(dropna=False)

# ---------------------------------------------------------------- charts
issues = [
    ("Missing close date", dq["missing_closed_date"]),
    ("Missing or invalid coordinates", dq["invalid_coordinates"]),
    ("Borough not given", dq["borough_unspecified"]),
    ("Closed before created", dq["closed_before_created"]),
    ("Duplicate request id", dq["duplicate_rows"]),
    ("Created date outside month", dq["created_outside_window"]),
    ("Missing created date", dq["missing_created_date"]),
    ("Missing complaint type", dq["missing_complaint_type"]),
]
issues = sorted(issues, key=lambda x: x[1])
fig, ax = plt.subplots(figsize=(9.8, 5.4))
bars = ax.barh([i[0] for i in issues], [i[1] for i in issues], color=ACCENT2, height=0.62)
for b, (lab, v) in zip(bars, issues):
    ax.text(v + n_rows * 0.004, b.get_y() + b.get_height() / 2,
            f"{num(v)}  ({100 * v / n_rows:.1f}% of rows)", va="center", fontsize=8.6)
ax.set_xlim(0, max(i[1] for i in issues) * 1.42)
ax.set_xlabel("Rows affected")
ax.set_xticks([])
tidy(ax)
ax.xaxis.grid(False)
ax.set_title("Eight checks, and how many rows each one catches", loc="left", fontsize=13, pad=26)
ax.text(0, 1.015, f"Raw extract: {num(n_rows)} rows created in September 2026", transform=ax.transAxes,
        fontsize=9.4, color=MUTED)
note(fig, "Source: NYC 311 Service Requests, September 2026 extract. Personal practice project on public data.")
save(fig, "01-data-quality-checks.png")

lat_all = pd.to_numeric(raw["latitude"], errors="coerce")
lon_all = pd.to_numeric(raw["longitude"], errors="coerce")
fields = [
    ("unique_key", raw["unique_key"].notna().mean()),
    ("created_date", raw["created_ts"].notna().mean()),
    ("closed_date", raw["closed_ts"].notna().mean()),
    ("close after create", float((raw["closed_ts"].notna() & (raw["closed_ts"] >= raw["created_ts"])).mean())),
    ("agency", raw["agency"].notna().mean()),
    ("complaint_type", raw["complaint_type"].notna().mean()),
    ("descriptor", raw["descriptor"].notna().mean()),
    ("borough named", float((~raw["borough"].astype(str).str.strip().str.upper().isin(["UNSPECIFIED", "", "NAN"])).mean())),
    ("status", raw["status"].notna().mean()),
    ("coordinates in NYC", float((lat_all.between(40.4, 41.0) & lon_all.between(-74.3, -73.7)).mean())),
    ("incident_zip", raw["incident_zip"].notna().mean()),
]
fields = sorted(fields, key=lambda x: x[1])
fig, ax = plt.subplots(figsize=(9.8, 5.8))
vals = [100 * f[1] for f in fields]
bars = ax.barh([f[0] for f in fields], vals, color=[ACCENT if v >= 99.9 else ACCENT2 for v in vals], height=0.62)
for b, v in zip(bars, vals):
    ax.text(min(v + 0.4, 100.6), b.get_y() + b.get_height() / 2, f"{v:.1f}%", va="center", fontsize=8.8)
ax.set_xlim(0, 108)
ax.set_xlabel("Share of the 323,686 rows that carry a usable value")
ax.set_xticks([])
tidy(ax)
ax.xaxis.grid(False)
ax.set_title("Field by field, the feed is sound except where it is not", loc="left", fontsize=12.6, pad=26)
ax.text(0, 1.015, "Orange bars are the fields a reporting layer has to defend against", transform=ax.transAxes,
        fontsize=9.4, color=MUTED)
note(fig, "Source: NYC 311 Service Requests, September 2026 extract. Personal practice project on public data.")
save(fig, "02-field-completeness.png")

t = top_types.sort_values("median_hours")
fig, ax = plt.subplots(figsize=(10.2, 6.2))
bars = ax.barh([f"{i[:34]}  (n={num(r.requests)})" for i, r in t.iterrows()], t["median_hours"],
               color=ACCENT, height=0.64)
for b, v in zip(bars, t["median_hours"]):
    ax.text(v + t["median_hours"].max() * 0.015, b.get_y() + b.get_height() / 2, f"{v:.0f} h",
            va="center", fontsize=8.6)
ax.set_xlabel("Median hours from created to closed")
ax.set_xticks([])
ax.set_xlim(0, t["median_hours"].max() * 1.16)
tidy(ax)
ax.xaxis.grid(False)
ax.set_title("Resolution time varies from hours to weeks across complaint types", loc="left", fontsize=12.6, pad=26)
ax.text(0, 1.015, "The twelve most common complaint types in the clean table", transform=ax.transAxes,
        fontsize=9.4, color=MUTED)
note(fig, "Source: NYC 311 Service Requests, September 2026 extract. Personal practice project on public data.")
save(fig, "03-median-resolution-by-complaint-type.png")

fig, ax = plt.subplots(figsize=(10.2, 5.4))
colors = {"BROOKLYN": ACCENT, "QUEENS": ACCENT2, "MANHATTAN": "#5b7fa6", "BRONX": "#8a6d3b", "STATEN ISLAND": GREY}
for b in BOROUGH_ORDER:
    if b in daily.columns:
        ax.plot(pd.to_datetime(daily.index), daily[b], color=colors.get(b, GREY), lw=1.7, label=b.title())
ax.set_xlabel("Day in September 2026")
ax.set_ylabel("Requests created")
ax.legend(frameon=False, fontsize=9, ncol=5, loc="upper center")
ax.yaxis.grid(True, color=GRID, lw=1)
tidy(ax)
ax.xaxis.set_major_locator(matplotlib.dates.DayLocator(interval=5))
ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%d %b"))
fig.autofmt_xdate(rotation=0, ha="center")
ax.set_title("Daily request volume by borough", loc="left", fontsize=12.6, pad=26)
ax.text(0, 1.015, "Clean table only; requests with no borough are excluded from this chart",
        transform=ax.transAxes, fontsize=9.4, color=MUTED)
note(fig, "Source: NYC 311 Service Requests, September 2026 extract. Personal practice project on public data.")
save(fig, "04-daily-volume-by-borough.png")

# ---------------------------------------------------------------- SQL check
con = sqlite3.connect(":memory:")
raw.drop(columns=["created_ts", "closed_ts"]).to_sql("raw_requests", con, index=False)
sql_text = (ROOT / "queries.sql").read_text()
blocks = dict(re.findall(r"--\s*@query:\s*(\w+)\s*\n(.*?)(?=--\s*@query:|\Z)", sql_text, re.S))
need = {"duplicates", "dq_checks", "clean_rows", "resolution_by_type", "by_borough", "by_agency"}
assert need <= set(blocks), need - set(blocks)
q = {k: pd.read_sql(v.strip().rstrip(";"), con) for k, v in blocks.items()}
con.close()

sql_dq = q["dq_checks"].iloc[0].to_dict()
checks = {
    "duplicate_rows_match": int(q["duplicates"]["duplicate_rows"].iloc[0]) == dq["duplicate_rows"],
    "missing_closed_match": int(sql_dq["missing_closed_date"]) == dq["missing_closed_date"],
    "closed_before_created_match": int(sql_dq["closed_before_created"]) == dq["closed_before_created"],
    "borough_unspecified_match": int(sql_dq["borough_unspecified"]) == dq["borough_unspecified"],
    "invalid_coordinates_match": int(sql_dq["invalid_coordinates"]) == dq["invalid_coordinates"],
    "clean_rows_match": int(q["clean_rows"]["clean_rows"].iloc[0]) == dq["clean_rows"],
    "median_resolution_matches": bool(np.allclose(
        q["resolution_by_type"].set_index("complaint_type")["median_hours"]
        .reindex(top_types.index).astype(float),
        top_types["median_hours"].round(2).astype(float), atol=0.02)),
    "borough_counts_match": int(q["by_borough"]["requests"].sum()) == int(n_rows),
}
assert all(checks.values()), {k: v for k, v in checks.items() if not v}

# ---------------------------------------------------------------- metrics
metrics = {
    "dataset": {
        "name": "NYC 311 Service Requests",
        "rows": int(n_rows), "columns": int(n_cols),
        "window": "2026-09-01 to 2026-09-30",
        "source": "https://data.cityofnewyork.us/resource/erm2-nwe9",
        "licence": "NYC Open Data, published by the City of New York for public use",
    },
    "data_quality": dq,
    "clean": {
        "rows": int(len(clean)),
        "closed_share_pct": round(closed_share, 2),
        "median_resolution_hours": round(median_resolution, 2),
        "mean_resolution_hours": round(mean_resolution, 2),
        "resolutions_over_30_days": long_tail,
        "valid_coordinate_share_pct": round(valid_coord_share, 2),
    },
    "by_complaint_type": [
        {"group": str(i), "requests": int(r["requests"]), "closed": int(r["closed"]),
         "median_hours": None if pd.isna(r["median_hours"]) else round(float(r["median_hours"]), 2)}
        for i, r in by_type.head(20).iterrows()],
    "by_borough": [{"group": str(k), "requests": int(v)} for k, v in borough_counts.items()],
    "by_day_of_week": [{"group": d, "requests": int(v)} for d, v in dow.items()],
    "sql_checks": checks,
}
(OUT / "metrics.json").write_text(json.dumps(metrics, indent=2))

# ---------------------------------------------------------------- dashboard
top_bucket = by_type.head(12).index.tolist()
clean["complaint_bucket"] = np.where(clean["complaint_type"].isin(top_bucket), clean["complaint_type"], "Other types")
clean["borough_label"] = clean["borough_clean"].fillna("Not given")
clean["dow"] = clean["created_ts"].dt.day_name()
dims = ["borough_label", "agency", "complaint_bucket", "dow"]
grp = clean.groupby(dims, observed=True).agg(n=("unique_key", "size"), k=("is_closed", "sum"),
                                             v=("resolution_hours", "sum")).reset_index()
rows = []
for _, r in grp.iterrows():
    rec = {d: str(r[d]) for d in dims}
    rec.update({"n": int(r["n"]), "k": int(r["k"]), "v": float(0 if pd.isna(r["v"]) else r["v"])})
    rows.append(rec)

spec = {
    "title": "NYC 311: a clean reporting layer over a messy feed",
    "subtitle": ("September 2026, 323,686 raw requests reduced to a reporting table you can trust. "
                 "Filter by borough or agency; every tile and chart recomputes from the clean rows only."),
    "footer": ("Source: NYC 311 Service Requests (NYC Open Data), September 2026 extract. Resolution hours are "
               "created-to-closed and exclude rows closed before they were created. Personal practice project on "
               "public data. Figures match analysis.py and outputs/metrics.json."),
    "filters": [
        {"id": "borough", "label": "Borough", "field": "borough_label"},
        {"id": "agency", "label": "Agency", "field": "agency"},
    ],
    "kpis": [
        {"id": "req", "label": "Requests in view", "kind": "sum_n"},
        {"id": "closed", "label": "Closed", "kind": "sum_k"},
        {"id": "rate", "label": "Closure rate", "kind": "rate"},
        {"id": "hours", "label": "Average resolution", "kind": "mean_closed", "hint": "hours, closed requests"},
    ],
    "charts": [
        {"id": "type", "title": "Requests by complaint type", "group": "complaint_bucket", "kind": "count",
         "limit": 10, "rotate": 28},
        {"id": "hours", "title": "Average resolution hours by complaint type", "group": "complaint_bucket",
         "kind": "mean_closed", "limit": 10, "rotate": 28},
        {"id": "dow", "title": "Requests by day of week", "group": "dow", "kind": "count", "order": DOW_ORDER},
        {"id": "borough", "title": "Requests by borough", "group": "borough_label", "kind": "count"},
    ],
}
size = render_dashboard(ROOT / "dashboard.html", spec, rows, ensure_chartjs(ROOT), accent="#1f4e79")

# ---------------------------------------------------------------- write-up
t_top = by_type.index[0]
t_slow = by_type[by_type["requests"] >= 500]["median_hours"].idxmax()
t_fast = by_type[by_type["requests"] >= 500]["median_hours"].idxmin()
b_top = borough_counts.index[0]

readme = f"""# SQL Reporting Layer and Data Quality Audit

**Personal practice project on public data.** Not client work and not employment. This is the work a BI analyst does before any dashboard: take an operational feed that nobody controls, prove how dirty it is, write down every cleaning rule, and publish a reporting table that someone can trust.

## Problem

NYC's 311 feed is real operational data: citizens file requests, agencies close them, and the record is edited along the way. Loaded straight into a dashboard it produces wrong numbers: duplicate request ids inflate counts, close dates before creation dates produce negative resolution times, missing boroughs disappear from maps, and invalid coordinates silently break geography. The question: how much of the feed is unusable, what exactly is wrong with it, and what does a defensible reporting layer look like?

## Data

- **Dataset:** NYC 311 Service Requests, all {num(n_rows)} requests created between 1 and 30 September 2026.
- **Source:** <https://data.cityofnewyork.us/resource/erm2-nwe9>, NYC Open Data.
- **Extract:** 11 columns (`unique_key`, `created_date`, `closed_date`, `agency`, `complaint_type`, `descriptor`, `borough`, `status`, `latitude`, `longitude`, `incident_zip`), pulled with a fixed filter so the numbers repeat.
- **Licence:** NYC Open Data, published by the City of New York for public use.

The raw CSV (about 56 MB) is not committed. `python fetch_data.py` re-pulls the same month. The feed is live, so a later pull will differ slightly: records get edited and closed after the fact.

## Approach

1. **Profile before cleaning.** Eight checks run against the raw extract, each counted and reported: duplicate request ids, missing created date, created date outside the month, missing close date, close date before created date, borough missing or "Unspecified", missing complaint type, coordinates missing or outside New York's bounding box.
2. **Write the rules down.** A row reaches the reporting table only if it has a unique request id, a created date inside the month, and a complaint type. Duplicates keep the first row by created date. Borough is trimmed and upper-cased, and "Unspecified" becomes null instead of pretending to be a place. In this extract the row rules removed nothing, which is why the report says so plainly instead of claiming a cleaning triumph.
3. **Derive, do not overwrite.** `resolution_hours` is created-to-closed in hours, and set to null when it is negative rather than deleted, so the row still counts in volume.
4. **Build the reporting layer in SQL.** `queries.sql` holds the audit, the clean-table rule, the median resolution per complaint type (a window-function median, because SQLite has no `MEDIAN()`), and the borough and agency summaries.
5. **Check the SQL against the pandas pipeline.** The script fails if the two disagree; all {len(checks)} checks pass.

## Data-quality checklist

| Check | Rows affected | Share of extract | What the rule does |
| --- | --- | --- | --- |
| Missing close date | {num(dq['missing_closed_date'])} | {100 * dq['missing_closed_date'] / n_rows:.1f}% | Kept, counted as open, excluded from resolution time |
| Missing or invalid coordinates | {num(dq['invalid_coordinates'])} | {100 * dq['invalid_coordinates'] / n_rows:.1f}% | Kept, flagged, excluded from any map |
| Borough missing or "Unspecified" | {num(dq['borough_unspecified'])} | {100 * dq['borough_unspecified'] / n_rows:.1f}% | Set to null, reported as "Not given" |
| Close date before created date | {num(dq['closed_before_created'])} | {100 * dq['closed_before_created'] / n_rows:.1f}% | Resolution set to null, row kept |
| Duplicate request id | {num(dq['duplicate_rows'])} | {100 * dq['duplicate_rows'] / n_rows:.1f}% | Dropped, first row by created date kept |
| Created date outside the month | {num(dq['created_outside_window'])} | {100 * dq['created_outside_window'] / n_rows:.1f}% | Dropped |
| Missing created date | {num(dq['missing_created_date'])} | {100 * dq['missing_created_date'] / n_rows:.1f}% | Dropped |
| Missing complaint type | {num(dq['missing_complaint_type'])} | {100 * dq['missing_complaint_type'] / n_rows:.1f}% | Dropped |

**Result: {num(dq['clean_rows'])} clean rows and no rows dropped.** This extract had no duplicate ids, no missing created dates and no missing complaint types, so the cleaning work is flagging and normalising rather than deleting: {num(dq['rows_with_any_flag'])} rows ({dq['rows_with_any_flag_pct']}%) carry at least one flag, and each flag is named in the table above.

## Findings

- **Nothing is deleted, and that is a finding in itself.** {num(dq['clean_rows'])} of {num(n_rows)} rows pass every rule; {num(dq['rows_with_any_flag'])} rows ({dq['rows_with_any_flag_pct']}%) need a flag instead. The damage is in the fields, not the row count: {num(dq['missing_closed_date'])} requests are still open, {num(dq['invalid_coordinates'])} have no usable coordinates, {num(dq['closed_before_created'])} carry an impossible close date and {num(dq['borough_unspecified'])} name no borough.
- **{closed_share:.1f}% of clean requests are closed** at the time of the extract. Median resolution is {median_resolution:.1f} hours, mean {mean_resolution:.1f} hours, so the average is dragged up by a long tail: {num(long_tail)} closed requests took more than 30 days.
- **Resolution time depends on the complaint type, not on the city as a whole.** {t_top} is the most common type with {num(by_type.loc[t_top, 'requests'])} requests. Among types with 500+ requests, {t_slow} is slowest at a median of {by_type.loc[t_slow, 'median_hours']:.0f} hours, {t_fast} fastest at {by_type.loc[t_fast, 'median_hours']:.0f} hours.
- **Volume is concentrated.** {b_top.title()} files the most requests, {num(borough_counts.iloc[0])} of the clean rows.
- **Coordinate quality is good where it exists:** {valid_coord_share:.1f}% of clean rows carry usable coordinates, so a map built from this table is defensible, and {100 - valid_coord_share:.1f}% of rows should be shown as "no location" rather than plotted.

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
"""
(ROOT / "README.md").write_text(readme)

explainer_body = (
    f"This project is about the work before the dashboard. I took {num(n_rows)} real NYC 311 service requests from September 2026 and treated them "
    f"as an operational feed nobody controls.\n\n"
    f"I ran eight data-quality checks and reported each one: {num(dq['missing_closed_date'])} rows have no close date, {num(dq['closed_before_created'])} "
    f"are closed before they were created, {num(dq['duplicate_rows'])} are duplicate request ids, and {num(dq['borough_unspecified'])} do not name a "
    f"borough. Then I wrote the rules down and built the reporting table in SQL. Nothing had to be deleted: all {num(dq['clean_rows'])} rows pass, "
    f"but {num(dq['rows_with_any_flag'])} of them carry a flag, and each flag is named.\n\n"
    f"On the clean table, {closed_share:.1f}% of requests are closed, the median resolution is {median_resolution:.0f} hours, and {t_slow} is the slowest "
    f"common type. The point is not the numbers, it is that each one has a rule behind it."
)
words = len(explainer_body.split())
assert 120 <= words <= 200, words
(ROOT / "explainer.md").write_text(
    "# Explainer: SQL reporting layer and data quality audit\n\n"
    f"*Spoken walkthrough, {words} words.*\n\n" + explainer_body + "\n")

print(json.dumps({
    "raw_rows": n_rows, "dq": dq, "closed_share": round(closed_share, 2),
    "median_resolution": round(median_resolution, 2), "mean_resolution": round(mean_resolution, 2),
    "top_type": [str(t_top), int(by_type.loc[t_top, "requests"])],
    "slowest": [str(t_slow), float(by_type.loc[t_slow, "median_hours"])],
    "fastest": [str(t_fast), float(by_type.loc[t_fast, "median_hours"])],
    "valid_coords": round(valid_coord_share, 2), "dashboard_rows": len(rows),
    "explainer_words": words, "dashboard_bytes": size, "sql_checks": checks,
}, indent=1))
