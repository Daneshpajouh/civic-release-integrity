# When aggregate counts can agree on the wrong release

This reproducible case study uses only public NYC 311 **aggregate** counts for
January 2026. It does not contain addresses, incident descriptions, request IDs,
locations below borough, or personal information. No corruption in the real NYC
data is alleged. All corruptions are deliberately injected.

Run from this directory: `python3 benchmark.py`. Compare with `result.json`.
The committed snapshot contains 2,040 day × agency × borough counts covering
348,558 requests. Its input digest is included in the result. The source is
[NYC Open Data, 311 Service Requests from 2020 to Present](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9/data);
see the [City's reuse FAQ](https://www.nyc.gov/opendata/get-started/FAQs).

SODA resource: `https://data.cityofnewyork.us/resource/erm2-nwe9.json`.
Select `date_trunc_ymd(created_date) as day,agency,borough,count(*) as requests`;
created-date interval `[2026-01-01, 2026-02-01)`; group and order by day, agency,
borough; JSON; limit 25000. A later download can differ as the City revises records.

| Controlled fault class | One-way totals | All pairwise totals | Full keyed comparison |
|---|---:|---:|---:|
| 750 balanced 2×2 moves, one axis fixed | 0/750 | 750/750 | 750/750 |
| 250 balanced 2×2×2 moves | 0/250 by construction | 0/250 | 250/250 |

In a 2×2×2 move, add or subtract the same positive number by the parity of
the cell's three indices. Every pairwise total sums a positive and a negative
adjustment, so it is unchanged. Total-preserving relocations are established
contingency-table constructions. We compare the corresponding check classes
in Python, **not** installed production versions of dbt or Great Expectations.
A documented full-key comparison such as [dbt audit_helper](https://docs.getdbt.com/blog/audit-helper-for-migration)
serves as a stronger reference when independent full data can be obtained.
Matching coarse totals cannot determine the unseen joint table. This is
a negative result about audit coverage, not a novel algorithm.
