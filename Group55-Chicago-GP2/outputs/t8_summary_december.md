# Task 8: Places to visit and neighbourhoods, December

Nightly budget: $200

## Summary (LLM, grounded)

December visitors can start at the Chicago Riverwalk in the Loop – a Wikipedia‑listed park with 22 hotels within 1 km; the cheapest is Warwick Allerton at $76/night. Nearby museums such as the Chicago Architecture Center (20 hotels, cheapest $76) and the American Writers Museum (19 hotels, cheapest $96) also have Wikipedia pages. On the Near North Side, the Illinois Holocaust Museum (22 hotels, $76) and the Richard H. Driehaus Museum (18 hotels, $76) are top picks. The Loop averaged 654 reported incidents; Near North Side averaged 847 reported incidents. For stays, Near North Side offers 14 hotels under $200 with a median price $134, and the Loop has 13 hotels at $159 median. Lincoln Park, Forest Glen and Beverly also have options, though Beverly has none within budget.

Number check: PASSED (attempts: 1, unsupported numbers: [])

## Top 10 places to visit

| rank | name | category | neighbourhood | has_wikipedia | area_avg_incidents | hotels_within_1km | cheapest_hotel_1km | cheapest_price_1km | score |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Chicago Riverwalk | park | Loop | True | 654.3 | 22 | Warwick Allerton - Chicago | 76 | 0.836 |
| 2 | McCormick Bridgehouse & Chicago River Museum | museum | Loop | True | 654.3 | 21 | Warwick Allerton - Chicago | 76 | 0.823 |
| 3 | Illinois Holocaust Museum Presents Experience360 | museum | Near North Side | True | 846.7 | 22 | Warwick Allerton - Chicago | 76 | 0.813 |
| 4 | Chicago Architecture Center | museum | Loop | True | 654.3 | 20 | Warwick Allerton - Chicago | 76 | 0.809 |
| 5 | American Writers Museum | museum | Loop | True | 654.3 | 19 | Holiday Inn Express Chicago - Magnificent Mile By IHG | 96 | 0.795 |
| 6 | Richard H. Driehaus Museum | museum | Near North Side | True | 846.7 | 18 | Warwick Allerton - Chicago | 76 | 0.759 |
| 7 | Millennium Park | park | Loop | True | 654.3 | 16 | The Congress Plaza Hotel & Convention Center | 99 | 0.754 |
| 8 | Pritzker Military Museum & Library | museum | Loop | True | 654.3 | 16 | The Congress Plaza Hotel & Convention Center | 99 | 0.754 |
| 9 | Begin Route 66 | attraction | Loop | True | 654.3 | 15 | The Congress Plaza Hotel & Convention Center | 99 | 0.741 |
| 10 | Ogden Plaza | park | Near North Side | True | 846.7 | 16 | Warwick Allerton - Chicago | 76 | 0.731 |

## Top 5 neighbourhoods

| rank | neighbourhood | attractions | avg_incidents | hotels_in_budget | median_price_in_budget | score |
|---|---|---|---|---|---|---|
| 1 | Near North Side | 49 | 846.7 | 14 | 133.5 | 0.673 |
| 2 | Loop | 35 | 654.3 | 13 | 159 | 0.556 |
| 3 | Lincoln Park | 53 | 305.3 | 1 | 126 | 0.516 |
| 4 | Forest Glen | 8 | 48.7 | 1 | 70 | 0.359 |
| 5 | Beverly | 9 | 69 | 0 |  | 0.33 |

## Sources

- Attractions: OpenStreetMap via Overpass API, (c) OpenStreetMap contributors (ODbL). Cache, retrieved 2026-12-06T01:50:17.874557+00:00.
- Reported incidents: City of Chicago crimes dataset 2022-2024 (Task 1/2), average for December.
- Hotel prices: Xotelo. 60 of 70 hotels checked have prices for these dates. 70 from our saved cache (oldest 0.2 h old).

Reported incidents describe a whole community area over 2022-2024 and are not a measure of risk to a visitor.