# Explainer: SQL reporting layer and data quality audit

*Spoken walkthrough, 136 words.*

This project is about the work before the dashboard. I took 323,686 real NYC 311 service requests from September 2026 and treated them as an operational feed nobody controls.

I ran eight data-quality checks and reported each one: 16,704 rows have no close date, 213 are closed before they were created, 0 are duplicate request ids, and 396 do not name a borough. Then I wrote the rules down and built the reporting table in SQL. Nothing had to be deleted: all 323,686 rows pass, but 22,006 of them carry a flag, and each flag is named.

On the clean table, 94.2% of requests are closed, the median resolution is 7 hours, and Food Establishment is the slowest common type. The point is not the numbers, it is that each one has a rule behind it.
