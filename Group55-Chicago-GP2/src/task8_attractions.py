"""
Task 8: Places to visit and best neighbourhoods.

Data:
  - Attractions from OpenStreetMap through the Overpass API (one query,
    cached in cache/attractions). Data (c) OpenStreetMap contributors, ODbL.
  - Reported incidents for the chosen month from Task 2 (Dev's
    get_monthly_outlook).
  - Hotels and prices from Task 4 (search_hotels) for a stay in that month.

Run from inside Group55-Chicago-GP2:
  python src/task8_attractions.py                 # July and December, $200 budget
  python src/task8_attractions.py --months 7 --budget 180
"""

import argparse
import calendar
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

import task4_hotels
from geo_utils import community_area_name, find_community_area, haversine_km
from llm_client import counted_request, grounded_summary
from task2_outlook import get_monthly_outlook

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "outputs"

# Route Task 4's API calls through the counter as well (Task 7)
task4_hotels.cached_request = counted_request

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",                  # main server
    "https://overpass.kumi.systems/api/interpreter",            # public mirrors
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
USER_AGENT = "SafeStay-CS4371-Group55/1.0 (UT Dallas student project)"

# Chicago bounding box: south, west, north, east. The ray-casting step
# afterwards drops anything in the box that is outside the city.
CHICAGO_BBOX = (41.644, -87.940, 42.023, -87.524)

TOURISM_TYPES = ["museum", "gallery", "viewpoint", "zoo", "aquarium",
                 "theme_park", "attraction"]

HOTEL_RADIUS_KM = 1.0

# Scoring weights (justified in the report)
ATTRACTION_WEIGHTS = {"wikipedia": 0.5, "hotels_nearby": 0.3, "incidents": 0.2}
AREA_WEIGHTS = {"attractions": 0.4, "hotels_in_budget": 0.3, "incidents": 0.3}


class AttractionServiceUnavailable(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# 1. Attractions from OpenStreetMap
# ---------------------------------------------------------------------------

def overpass_queries():
    """
    Two small queries (the course asks us to keep Overpass queries small):
      1. named tourism places (museum, gallery, viewpoint, zoo, ...)
      2. named parks that OSM links to Wikipedia or Wikidata. Chicago has
         hundreds of named parks, mostly small playlots; only linked parks
         are kept, so we ask the server for just those.
    nwr = nodes, ways and relations; "out center" gives ways/relations a
    single centre coordinate so every result has one lat/lon.
    """
    s, w, n, e = CHICAGO_BBOX
    bbox = f"({s},{w},{n},{e})"
    tourism = "|".join(TOURISM_TYPES)
    return {
        "tourism": f'[out:json][timeout:60];'
                   f'nwr["tourism"~"^({tourism})$"]["name"]{bbox};'
                   f'out center tags;',
        "parks": f'[out:json][timeout:60];'
                 f'(nwr["leisure"="park"]["name"]["wikidata"]{bbox};'
                 f'nwr["leisure"="park"]["name"]["wikipedia"]{bbox};);'
                 f'out center tags;',
    }


def _valid_overpass(data):
    """Overpass reports timeouts inside a 200 response as a 'remark'."""
    return (isinstance(data, dict) and "elements" in data
            and not ("runtime error" in str(data.get("remark", "")).lower()
                     and not data["elements"]))


def run_overpass(query, refresh=False):
    """POST one query, cached. Tries each server in turn; records every error."""
    errors = []
    for url in OVERPASS_URLS:
        try:
            result = counted_request(
                url, method="POST", form_data={"data": query},
                headers={"User-Agent": USER_AGENT},
                refresh=refresh, cache_group="attractions")
            if not _valid_overpass(result["data"]) and result["source"] == "Cache":
                result = counted_request(     # never reuse a cached error reply
                    url, method="POST", form_data={"data": query},
                    headers={"User-Agent": USER_AGENT},
                    refresh=True, cache_group="attractions")
            if _valid_overpass(result["data"]):
                return result
            errors.append(f"{url}: {str(result['data'].get('remark'))[:120]}")
        except Exception as exc:
            errors.append(f"{url}: {type(exc).__name__}: {str(exc)[:120]}")
    raise AttractionServiceUnavailable(
        "OpenStreetMap's Overpass service is not responding and no saved "
        "attraction data is available.\n  " + "\n  ".join(errors))


def fetch_osm_elements(refresh=False):
    """Runs both queries. Returns (elements, info about the oldest response)."""
    elements, results = [], []
    for query in overpass_queries().values():
        result = run_overpass(query, refresh=refresh)
        elements += result["data"]["elements"]
        results.append(result)
    oldest = min(results, key=lambda r: r["retrieved_at"])
    sources = {r["source"] for r in results}
    return elements, {"source": " / ".join(sorted(sources)),
                      "retrieved_at": oldest["retrieved_at"]}


def load_attractions(refresh=False):
    """
    Returns (attractions_df, info). One row per named attraction inside
    Chicago with: name, category, latitude, longitude, has_wikipedia,
    community_area, neighbourhood, osm_id.

    Parks: Overpass returns every named park (hundreds of small playlots), so
    we keep a park only if OSM links it to Wikipedia or Wikidata. All other
    attraction types are kept whether or not they have a Wikipedia link.
    """
    elements, result = fetch_osm_elements(refresh=refresh)
    info = {"source": result["source"], "retrieved_at": result["retrieved_at"],
            "osm_elements": len(elements)}

    rows = []
    for el in elements:
        tags = el.get("tags", {})
        name = tags.get("name")
        if not name:
            continue

        if "lat" in el:                      # node
            lat, lon = el["lat"], el["lon"]
        elif "center" in el:                 # way / relation with out center
            lat, lon = el["center"]["lat"], el["center"]["lon"]
        else:
            continue

        tourism = tags.get("tourism")
        category = tourism if tourism in TOURISM_TYPES else "park"
        has_wiki = bool(tags.get("wikipedia") or tags.get("wikidata"))

        if category == "park" and not has_wiki:
            continue

        area = find_community_area(lat, lon)
        if area is None:
            continue                         # in the bounding box, not in Chicago

        rows.append({
            "name": name,
            "category": category,
            "latitude": float(lat),
            "longitude": float(lon),
            "has_wikipedia": has_wiki,
            "community_area": int(area),
            "neighbourhood": community_area_name(area),
            "osm_id": f"{el['type']}/{el['id']}",
        })

    df = pd.DataFrame(rows)
    info["named_in_chicago"] = len(df)

    # The same place is often mapped twice (e.g. a museum building and its
    # grounds). Keep one row per name, preferring the one with Wikipedia.
    df["name_key"] = df["name"].str.casefold().str.strip()
    df = (df.sort_values(["name_key", "has_wikipedia"], ascending=[True, False])
            .drop_duplicates("name_key")
            .drop(columns="name_key")
            .reset_index(drop=True))
    info["after_dedup"] = len(df)
    return df, info


# ---------------------------------------------------------------------------
# 2. Context for each attraction
# ---------------------------------------------------------------------------

def month_incidents(month):
    """Task 2 average reported incidents per community area for the month."""
    outlook = get_monthly_outlook(month)
    return outlook.set_index("community_area")["avg_incidents"].round(1)


def add_context(attractions, hotels, month):
    """
    Adds, for each attraction:
      area_avg_incidents      Task 2 average for its community area that month
      hotels_within_1km       Task 4 hotels with a price within 1 km (haversine)
      cheapest_hotel_1km, cheapest_price_1km
    """
    incidents = month_incidents(month)
    priced = hotels.dropna(subset=["cheapest_price_per_night"])

    out = attractions.copy()
    out["area_avg_incidents"] = out["community_area"].map(incidents)

    counts, cheapest_names, cheapest_prices = [], [], []
    for a in out.itertuples(index=False):
        dist = priced.apply(lambda h: haversine_km(a.latitude, a.longitude,
                                                   h["latitude"], h["longitude"]),
                            axis=1) if len(priced) else pd.Series(dtype=float)
        near = priced[dist <= HOTEL_RADIUS_KM] if len(priced) else priced
        counts.append(len(near))
        if len(near):
            best = near.sort_values("cheapest_price_per_night").iloc[0]
            cheapest_names.append(best["hotel"])
            cheapest_prices.append(best["cheapest_price_per_night"])
        else:
            cheapest_names.append(None)
            cheapest_prices.append(None)

    out["hotels_within_1km"] = counts
    out["cheapest_hotel_1km"] = cheapest_names
    out["cheapest_price_1km"] = cheapest_prices
    return out


# ---------------------------------------------------------------------------
# 3. Scoring and ranking
# ---------------------------------------------------------------------------

def _minmax(series):
    lo, hi = series.min(), series.max()
    if pd.isna(lo) or hi == lo:
        return pd.Series(0.0, index=series.index)
    return (series - lo) / (hi - lo)


def rank_attractions(attractions, categories=None, top_n=10):
    """
    score = 0.5 * has_wikipedia                 (well-known place)
          + 0.3 * hotels_within_1km, scaled 0-1 (easy to stay nearby)
          + 0.2 * (1 - incident percentile)     (fewer reported incidents in the area that month)

    The incident weight is deliberately the smallest: area totals of reported
    incidents describe the whole community area, not the attraction or a
    visitor's risk, so they should only nudge the ranking.
    categories: optional list (e.g. ["museum", "gallery"]) to filter first.
    """
    df = attractions.copy()
    if categories:
        df = df[df["category"].isin(categories)]

    w = ATTRACTION_WEIGHTS
    df["score"] = (w["wikipedia"] * df["has_wikipedia"].astype(float)
                   + w["hotels_nearby"] * _minmax(df["hotels_within_1km"])
                   + w["incidents"] * (1 - df["area_avg_incidents"].rank(pct=True)))
    df["score"] = df["score"].round(3)
    df = df.sort_values(["score", "name"], ascending=[False, True]).reset_index(drop=True)
    df.insert(0, "rank", range(1, len(df) + 1))
    return df, df.head(top_n)


def rank_neighbourhoods(attractions, hotels, month, budget, top_n=5):
    """
    One row per community area that has at least one attraction:
      attractions, wikipedia_attractions, avg_incidents (Task 2, that month),
      hotels_in_budget, median_price_in_budget

    score = 0.4 * attractions, scaled 0-1
          + 0.3 * hotels_in_budget, scaled 0-1
          + 0.3 * (1 - incident percentile)
    """
    incidents = month_incidents(month)
    priced = hotels.dropna(subset=["cheapest_price_per_night"])
    in_budget = priced[priced["cheapest_price_per_night"] <= budget]

    areas = attractions.groupby("community_area").agg(
        attractions=("name", "count"),
        wikipedia_attractions=("has_wikipedia", "sum"),
    ).reset_index()

    hotel_stats = in_budget.groupby("community_area").agg(
        hotels_in_budget=("hotel", "count"),
        median_price_in_budget=("cheapest_price_per_night", "median"),
    ).reset_index()

    areas = areas.merge(hotel_stats, on="community_area", how="left")
    areas["hotels_in_budget"] = areas["hotels_in_budget"].fillna(0).astype(int)
    areas["neighbourhood"] = areas["community_area"].map(community_area_name)
    areas["avg_incidents"] = areas["community_area"].map(incidents)
    areas["budget"] = budget
    areas["month"] = month

    w = AREA_WEIGHTS
    areas["score"] = (w["attractions"] * _minmax(areas["attractions"])
                      + w["hotels_in_budget"] * _minmax(areas["hotels_in_budget"])
                      + w["incidents"] * (1 - areas["avg_incidents"].rank(pct=True)))
    areas["score"] = areas["score"].round(3)

    areas = areas.sort_values(["score", "neighbourhood"], ascending=[False, True])
    areas = areas.reset_index(drop=True)
    areas.insert(0, "rank", range(1, len(areas) + 1))

    cols = ["rank", "community_area", "neighbourhood", "attractions",
            "wikipedia_attractions", "avg_incidents", "hotels_in_budget",
            "median_price_in_budget", "budget", "month", "score"]
    areas = areas[cols]
    return areas, areas.head(top_n)


# ---------------------------------------------------------------------------
# 4. Grounded LLM summary
# ---------------------------------------------------------------------------

SUMMARY_INSTRUCTIONS = (
    "You write a short traveler-friendly summary (at most 130 words) of the "
    "best places to visit and the best neighbourhoods to stay in or explore "
    "in Chicago for the month given. Mention a few of the top places and the "
    "top neighbourhoods and why they rank well (Wikipedia-listed, hotels "
    "nearby and their prices, attractions in the area). When you mention "
    "reported incidents, call them reported incidents for that month.")

PLACE_COLS = ["rank", "name", "category", "neighbourhood", "has_wikipedia",
              "area_avg_incidents", "hotels_within_1km", "cheapest_hotel_1km",
              "cheapest_price_1km"]
AREA_COLS = ["rank", "neighbourhood", "attractions", "avg_incidents",
             "hotels_in_budget", "median_price_in_budget"]


def summary_data_text(top_places, top_areas, month, budget):
    """The exact CSV text sent to the LLM (and used by the number check)."""
    places = top_places[PLACE_COLS].copy()
    places["cheapest_price_1km"] = places["cheapest_price_1km"].round(0)
    areas = top_areas[AREA_COLS].copy()
    areas["median_price_in_budget"] = areas["median_price_in_budget"].round(0)
    return (f"Month: {calendar.month_name[month]}\n"
            f"Nightly budget (USD): {budget:g}\n\n"
            f"Top 10 places to visit:\n{places.to_csv(index=False)}\n"
            f"Top 5 neighbourhoods:\n{areas.to_csv(index=False)}")


def summarise(top_places, top_areas, month, budget):
    data_text = summary_data_text(top_places, top_areas, month, budget)
    summary, check = grounded_summary(SUMMARY_INSTRUCTIONS, data_text)
    return summary, check, data_text


# ---------------------------------------------------------------------------
# 5. Everything for one month (used by the CLI and the web app)
# ---------------------------------------------------------------------------

def stay_dates_for_month(month, nights=2):
    """Next bookable check-in in that month: the 15th, or the next valid day."""
    today = date.today()
    year = today.year if month >= today.month else today.year + 1
    check_in = date(year, month, 15)
    if check_in <= today:
        check_in = today + timedelta(days=1)
    return check_in.isoformat(), nights


def places_for_month(month, budget, hotels=None, categories=None,
                     refresh=False, with_summary=True, n_hotels=60):
    """
    Returns a dict with all Task 8 results for one month.
    hotels: a Task 4 result to reuse (e.g. from the web app); if None, runs a
            Task 4 search for a 2-night stay in that month.
    """
    hotel_status = None
    if hotels is None:
        check_in, nights = stay_dates_for_month(month)
        hotels, hotel_status = task4_hotels.search_hotels(
            check_in, nights, guests=2, n_hotels=n_hotels, refresh=refresh)

    attractions, osm_info = load_attractions(refresh=refresh)
    attractions = add_context(attractions, hotels, month)
    all_places, top_places = rank_attractions(attractions, categories)
    all_areas, top_areas = rank_neighbourhoods(
        attractions if not categories else attractions[attractions["category"].isin(categories)],
        hotels, month, budget)

    result = {
        "month": month, "budget": budget,
        "attractions": all_places, "top_places": top_places,
        "neighbourhoods": all_areas, "top_areas": top_areas,
        "hotels": hotels, "hotel_status": hotel_status, "osm_info": osm_info,
        "summary": None, "check": None, "data_text": None,
    }
    if with_summary:
        result["summary"], result["check"], result["data_text"] = summarise(
            top_places, top_areas, month, budget)
    return result


# ---------------------------------------------------------------------------
# Command line: t8_attractions_<month>.csv, t8_neighbourhoods_<month>.csv,
#               t8_summary_<month>.md
# ---------------------------------------------------------------------------

def md_table(df):
    """Small markdown table writer (avoids needing the tabulate package)."""
    def cell(v):
        if pd.isna(v):
            return ""
        return f"{v:g}" if isinstance(v, float) else str(v)
    header = "| " + " | ".join(df.columns) + " |"
    rule = "|" + "|".join("---" for _ in df.columns) + "|"
    rows = ["| " + " | ".join(cell(v) for v in row) + " |"
            for row in df.itertuples(index=False)]
    return "\n".join([header, rule] + rows)


def write_outputs(r):
    name = calendar.month_name[r["month"]].lower()
    OUTPUT_DIR.mkdir(exist_ok=True)
    r["attractions"].to_csv(OUTPUT_DIR / f"t8_attractions_{name}.csv", index=False)
    r["neighbourhoods"].to_csv(OUTPUT_DIR / f"t8_neighbourhoods_{name}.csv", index=False)

    hs = r["hotel_status"]
    hotel_line = (task4_hotels.status_message(hs) if hs else "Hotels supplied by caller.")
    check = r["check"] or {}
    lines = [
        f"# Task 8: Places to visit and neighbourhoods, {calendar.month_name[r['month']]}",
        "",
        f"Nightly budget: ${r['budget']:g}",
        "",
        "## Summary (LLM, grounded)",
        "",
        r["summary"] if r["summary"] else
        "_The LLM summary did not pass the number check, so only the tables are shown._",
        "",
        f"Number check: {'PASSED' if check.get('passed') else 'FAILED'} "
        f"(attempts: {check.get('attempts')}, unsupported numbers: {check.get('unsupported')})",
        "",
        "## Top 10 places to visit",
        "",
        md_table(r["top_places"][PLACE_COLS + ["score"]]),
        "",
        "## Top 5 neighbourhoods",
        "",
        md_table(r["top_areas"][AREA_COLS + ["score"]]),
        "",
        "## Sources",
        "",
        f"- Attractions: OpenStreetMap via Overpass API, (c) OpenStreetMap contributors (ODbL). "
        f"{r['osm_info']['source']}, retrieved {r['osm_info']['retrieved_at']}.",
        f"- Reported incidents: City of Chicago crimes dataset 2022-2024 (Task 1/2), "
        f"average for {calendar.month_name[r['month']]}.",
        f"- Hotel prices: Xotelo. {hotel_line}",
        "",
        "Reported incidents describe a whole community area over 2022-2024 and "
        "are not a measure of risk to a visitor.",
    ]
    (OUTPUT_DIR / f"t8_summary_{name}.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Task 8 places and neighbourhoods")
    parser.add_argument("--months", type=int, nargs="+", default=[7, 12])
    parser.add_argument("--budget", type=float, default=200)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--no-summary", action="store_true")
    args = parser.parse_args()

    for month in args.months:
        label = calendar.month_name[month]
        print(f"\n=== {label} (budget ${args.budget:g}) ===")
        try:
            r = places_for_month(month, args.budget, refresh=args.refresh,
                                 with_summary=not args.no_summary)
        except (AttractionServiceUnavailable,
                task4_hotels.HotelServiceUnavailable) as exc:
            raise SystemExit(str(exc))

        info = r["osm_info"]
        print(f"OSM: {info['osm_elements']} elements -> {info['named_in_chicago']} "
              f"named attractions in Chicago -> {info['after_dedup']} after removing "
              f"duplicates [{info['source']}]")
        print(f"Wikipedia-linked: {int(r['attractions']['has_wikipedia'].sum())}")
        if r["hotel_status"]:
            print("Hotels:", task4_hotels.status_message(r["hotel_status"]))

        print("\nTop 10 places:")
        print(r["top_places"][["rank", "name", "category", "neighbourhood",
                               "hotels_within_1km", "cheapest_price_1km",
                               "score"]].to_string(index=False))
        print("\nTop 5 neighbourhoods:")
        print(r["top_areas"][["rank", "neighbourhood", "attractions",
                              "avg_incidents", "hotels_in_budget",
                              "median_price_in_budget", "score"]].to_string(index=False))
        if not args.no_summary:
            print("\nNumber check:", r["check"])
            print("Summary:", r["summary"] or "(tables only)")

        write_outputs(r)
        print(f"Saved t8_attractions_{label.lower()}.csv, "
              f"t8_neighbourhoods_{label.lower()}.csv, t8_summary_{label.lower()}.md")


if __name__ == "__main__":
    main()
