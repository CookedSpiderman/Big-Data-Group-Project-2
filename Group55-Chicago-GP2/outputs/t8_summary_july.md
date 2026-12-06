# Task 8: Places to visit and neighbourhoods, July

Nightly budget: $200

## Summary (LLM, grounded)

In July, Chicago’s Loop shines with top attractions like the Chicago Riverwalk, Chicago Architecture Center and Millennium Park—all Wikipedia‑listed, each seeing about 915 reported incidents for that month and surrounded by 16‑23 hotels within 1 km. The cheapest nearby option is Warwick Allerton – Chicago at $233, or River Hotel Chicago at $256, just above a $200 nightly budget but offering easy access to the sights.

Near North Side ranks first among neighbourhoods, boasting 49 attractions, 1,090 reported incidents for that month and a budget‑friendly hotel at a median $185. North Park, Norwood Park, North Center and Ashburn each offer a handful of attractions, low incident counts (≈ 83‑194) and at least one hotel under $200 (median $73‑199). These areas give visitors plenty of culture, parks and museum experiences within walking distance.

Number check: PASSED (attempts: 1, unsupported numbers: [])

## Top 10 places to visit

| rank | name | category | neighbourhood | has_wikipedia | area_avg_incidents | hotels_within_1km | cheapest_hotel_1km | cheapest_price_1km | score |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Chicago Riverwalk | park | Loop | True | 915.3 | 23 | Warwick Allerton - Chicago | 233 | 0.834 |
| 2 | McCormick Bridgehouse & Chicago River Museum | museum | Loop | True | 915.3 | 22 | Warwick Allerton - Chicago | 233 | 0.821 |
| 3 | Illinois Holocaust Museum Presents Experience360 | museum | Near North Side | True | 1090 | 23 | Warwick Allerton - Chicago | 233 | 0.813 |
| 4 | Chicago Architecture Center | museum | Loop | True | 915.3 | 21 | Warwick Allerton - Chicago | 233 | 0.808 |
| 5 | American Writers Museum | museum | Loop | True | 915.3 | 20 | River Hotel Chicago | 256 | 0.795 |
| 6 | Richard H. Driehaus Museum | museum | Near North Side | True | 1090 | 20 | Warwick Allerton - Chicago | 233 | 0.774 |
| 7 | Ogden Plaza | park | Near North Side | True | 1090 | 18 | Warwick Allerton - Chicago | 233 | 0.748 |
| 8 | River Esplanade | park | Near North Side | True | 1090 | 18 | Warwick Allerton - Chicago | 233 | 0.748 |
| 9 | Millennium Park | park | Loop | True | 915.3 | 16 | River Hotel Chicago | 256 | 0.743 |
| 10 | Pritzker Military Museum & Library | museum | Loop | True | 915.3 | 16 | River Hotel Chicago | 256 | 0.743 |

## Top 5 neighbourhoods

| rank | neighbourhood | attractions | avg_incidents | hotels_in_budget | median_price_in_budget | score |
|---|---|---|---|---|---|---|
| 1 | Near North Side | 49 | 1090 | 1 | 185 | 0.673 |
| 2 | North Park | 4 | 82.7 | 1 | 73 | 0.588 |
| 3 | Norwood Park | 8 | 106.3 | 1 | 190 | 0.587 |
| 4 | North Center | 4 | 123 | 1 | 199 | 0.54 |
| 5 | Ashburn | 7 | 194 | 1 | 86 | 0.518 |

## Sources

- Attractions: OpenStreetMap via Overpass API, (c) OpenStreetMap contributors (ODbL). Cache, retrieved 2026-12-06T01:50:17.874557+00:00.
- Reported incidents: City of Chicago crimes dataset 2022-2024 (Task 1/2), average for July.
- Hotel prices: Xotelo. 60 of 88 hotels checked have prices for these dates. 88 from our saved cache (oldest 0.4 h old).

Reported incidents describe a whole community area over 2022-2024 and are not a measure of risk to a visitor.