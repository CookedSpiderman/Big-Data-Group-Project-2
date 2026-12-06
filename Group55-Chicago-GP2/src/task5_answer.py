"""
Task 5 (part 2): answer from facts only.

handle_message(message, pending) is the single entry point used by the web
app (app.py) and by Task 7's evaluation:

  1. task5_assistant.understand()  -> LLM call #1: JSON fields, validated
  2. if the action is "answer": run the Task 2 / 4 / 6 / 8 code the request
     needs and turn the results into CSV text
  3. LLM call #2 writes the answer from that CSV text only
  4. number check (llm_client.grounded_summary); retry once; if it still
     fails, show the result tables without a written answer

Every reply carries its sources (dataset, API, retrieval time / cache age),
the number-check result, the time taken and the number of API calls.
"""

import calendar
import json
import time
from pathlib import Path

import pandas as pd

import task4_hotels
import task8_attractions
from llm_client import (CALL_LOG, counted_request, grounded_summary,
                        live_call_count, reset_call_log, LLMUnavailable)
from task2_outlook import get_monthly_outlook, get_ranked_lists
from task5_assistant import MONTH_NAMES, next_pending, understand
from geo_utils import haversine_km

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "outputs"

# Count Task 4's API calls too (Task 7 reports API calls per request)
task4_hotels.cached_request = counted_request

CHAT_HOTELS = 20        # hotels priced per chat search; keeps a live search near 1-1.5 minutes
                        # (the assignment suggests about 20 for the live demo search)
DEFAULT_PLACES_BUDGET = 200
DEFAULT_GUESTS = 1

INCIDENT_SOURCE = ("Reported incidents: City of Chicago crimes dataset "
                   "(Socrata ijzp-q8t2), 2022-2024, processed with Spark (Tasks 1-2).")
OSM_SOURCE = "Attractions: (c) OpenStreetMap contributors (ODbL), via the Overpass API."

PREFERENCE_CATEGORIES = {
    "museum": ["museum", "gallery"],
    "art": ["museum", "gallery"],
    "gallery": ["museum", "gallery"],
    "park": ["park"],
    "zoo": ["zoo", "aquarium"],
    "aquarium": ["zoo", "aquarium"],
    "view": ["viewpoint"],
}


# ---------------------------------------------------------------------------
# Running the task code
# ---------------------------------------------------------------------------

def _csv(df):
    return df.to_csv(index=False)


def outlook_block(month):
    outlook = get_monthly_outlook(month)
    ranked = get_ranked_lists(outlook)
    cols = ["list_type", "rank", "neighbourhood", "avg_incidents",
            "avg_persons", "avg_property", "city_share_pct", "seasonal_ratio"]
    table = ranked[cols].copy()
    table[["avg_incidents", "avg_persons", "avg_property"]] = \
        table[["avg_incidents", "avg_persons", "avg_property"]].round(1)
    table[["city_share_pct", "seasonal_ratio"]] = \
        table[["city_share_pct", "seasonal_ratio"]].round(2)
    title = f"Reported incidents by area, {MONTH_NAMES[month - 1]} (2022-2024 average)"
    return title, table, [INCIDENT_SOURCE]


def load_best_months():
    """Task 6 results (Dev's t6_best_months.csv)."""
    path = OUTPUT_DIR / "t6_best_months.csv"
    if not path.exists():
        return None
    return pd.read_csv(path)


def best_month_block():
    table = load_best_months()
    if table is None:
        return None
    table = table.round(2)
    sources = ["Temperatures: city_temperature.csv (Homework 2/4), 2020-2024.",
               INCIDENT_SOURCE]
    return "Best months to visit (Task 6)", table, sources


def hotel_search(details, n_hotels=CHAT_HOTELS):
    guests = details.get("guests") or DEFAULT_GUESTS
    hotels, status = task4_hotels.search_hotels(
        details["check_in"], details["nights"], guests, n_hotels=n_hotels)
    return hotels, status, guests


def hotel_sources(status):
    return [f"Hotel prices: Xotelo. {task4_hotels.status_message(status)} "
            f"Hotel list: {status['list_source']}."]


HOTEL_COLS = ["hotel", "neighbourhood", "cheapest_site",
              "cheapest_price_per_night", "total_price", "price_source"]


def hotels_blocks(details, hotels, status, guests):
    month = details["month"]
    budget = details.get("max_price_per_night")
    blocks = []

    priced = hotels.dropna(subset=["cheapest_price_per_night"])
    if budget:
        first, calmer, top5 = task4_hotels.cheapest_options(hotels, budget, month)
        pool = priced[priced["cheapest_price_per_night"] <= budget]
    else:
        top5 = task4_hotels.top5_incident_areas(month)
        pool = priced
        first = pool.sort_values("cheapest_price_per_night").iloc[0].to_dict() if len(pool) else None
        calmer_pool = pool[~pool["community_area"].isin(top5)]
        calmer = (calmer_pool.sort_values("cheapest_price_per_night").iloc[0].to_dict()
                  if len(calmer_pool) else None)

    top5_names = ", ".join(sorted(task4_hotels.community_area_name(a) for a in top5))
    key = pd.DataFrame([
        {"result": "Cheapest hotel" + (" within budget" if budget else ""),
         **({k: first[k] for k in HOTEL_COLS} if first else {"hotel": "none found"})},
        {"result": ("Cheapest" + (" within budget" if budget else "")
                    + " outside the 5 areas with most reported incidents this month"),
         **({k: calmer[k] for k in HOTEL_COLS} if calmer else {"hotel": "none found"})},
    ])
    blocks.append(("Cheapest options", key, hotel_sources(status)))

    site_cols = [c for c in hotels.columns if c.startswith("price_")
                 and c not in ("price_source", "price_error")]
    cheapest = pool.sort_values("cheapest_price_per_night").head(5)
    cheapest = cheapest[["hotel", "neighbourhood"] + site_cols
                        + ["cheapest_site", "cheapest_price_per_night", "total_price"]]
    cheapest = cheapest.dropna(axis=1, how="all")
    blocks.append(("Cheapest hotels" + (" within budget" if budget else "")
                   + ", price per night by booking site", cheapest, []))

    context = pd.DataFrame([{
        "check_in": details["check_in"], "nights": details["nights"],
        "guests": guests, "budget_per_night": budget,
        "hotels_checked": status["hotels"], "hotels_with_prices": status["with_prices"],
        "areas_with_most_reported_incidents_this_month": top5_names,
    }])
    blocks.append(("Search details", context, []))
    return blocks


def find_place(name, hotels):
    """A hotel in the search results, or else an OSM attraction, by name."""
    match = task4_hotels.find_hotel(hotels, name)
    if match is not None:
        return match["hotel"], match["latitude"], match["longitude"], match["hotel_key"]
    try:
        attractions, _ = task8_attractions.load_attractions()
    except task8_attractions.AttractionServiceUnavailable:
        return None
    s = name.strip().lower()
    hits = attractions[attractions["name"].str.lower().str.contains(s, regex=False)]
    if hits.empty:
        return None
    a = hits.sort_values("has_wikipedia", ascending=False).iloc[0]
    return a["name"], a["latitude"], a["longitude"], None


def nearby_block(details, hotels):
    place = find_place(details["near"], hotels)
    if place is None:
        return None
    name, lat, lon, key = place
    priced = hotels[hotels["hotel_key"] != key].copy()
    priced["distance_km"] = priced.apply(
        lambda h: haversine_km(lat, lon, h["latitude"], h["longitude"]), axis=1).round(2)
    near = priced[priced["distance_km"] <= task4_hotels.NEARBY_RADIUS_KM]
    near = near.sort_values(["cheapest_price_per_night", "distance_km"], na_position="last")
    budget = details.get("max_price_per_night")
    if budget:
        near = near[near["cheapest_price_per_night"].fillna(1e9) <= budget]
    table = near[["hotel", "neighbourhood", "distance_km", "cheapest_site",
                  "cheapest_price_per_night", "total_price"]].head(10)
    return f"Hotels within 2 km of {name}, cheapest first", table, []


def places_blocks(details, hotels=None):
    month = details["month"]
    budget = details.get("max_price_per_night") or DEFAULT_PLACES_BUDGET
    prefs = " ".join(details.get("preferences") or []).lower()
    categories = None
    for word, cats in PREFERENCE_CATEGORIES.items():
        if word in prefs:
            categories = sorted(set((categories or []) + cats))

    r = task8_attractions.places_for_month(
        month, budget, hotels=hotels, categories=categories,
        with_summary=False, n_hotels=CHAT_HOTELS)

    places = r["top_places"][["rank", "name", "category", "neighbourhood",
                              "has_wikipedia", "hotels_within_1km",
                              "cheapest_price_1km"]].copy()
    areas = r["top_areas"][["rank", "neighbourhood", "attractions",
                            "avg_incidents", "hotels_in_budget",
                            "median_price_in_budget"]].copy()
    places["cheapest_price_1km"] = places["cheapest_price_1km"].round(0)
    areas["median_price_in_budget"] = areas["median_price_in_budget"].round(0)

    sources = [OSM_SOURCE, INCIDENT_SOURCE]
    if r["hotel_status"]:
        sources += hotel_sources(r["hotel_status"])
    label = MONTH_NAMES[month - 1]
    return [(f"Top places to visit, {label}"
             + (f" ({', '.join(categories)})" if categories else ""), places, sources),
            (f"Top neighbourhoods, {label} (budget ${budget:g}/night)", areas, [])], r


def run_tasks(details):
    """Run only the task code this request needs. Returns (blocks, notes)."""
    intents = details.get("intents") or []
    blocks, notes = [], []
    hotels = status = guests = None

    if "hotels" in intents or "nearby" in intents:
        hotels, status, guests = hotel_search(details)

    if "outlook" in intents:
        blocks.append(outlook_block(details["month"]))

    if "hotels" in intents:
        blocks += hotels_blocks(details, hotels, status, guests)

    if "nearby" in intents:
        b = nearby_block(details, hotels)
        if b:
            blocks.append(b)
        else:
            notes.append(f"I couldn't find a hotel or attraction called "
                         f"'{details['near']}' in our Chicago data.")

    if "best_month" in intents:
        b = best_month_block()
        if b:
            blocks.append(b)
        else:
            notes.append("The best-month results (Task 6) are not available yet.")

    if "places" in intents:
        place_blocks, _ = places_blocks(details, hotels)
        blocks += place_blocks

    return blocks, notes


# ---------------------------------------------------------------------------
# LLM call #2: write the answer from the results
# ---------------------------------------------------------------------------

ANSWER_BASE = """You are SafeStay, a trip-planning assistant for Chicago.
Answer the traveler's request using ONLY the results provided.
Answer only what the traveler asked. Do not add sections or headings for topics they did not ask about.
{guidance}
Never start by saying what the data does not contain. If a result says "none found" or a count
is 0, say so plainly and suggest changing the budget or dates. Hotels are only "nearby" if the
results give a distance. At most 150 words. Do not claim to make bookings; the traveler books on
the booking site. Do not list sources; the app shows them."""

# Only the guidance for the kinds of question in this request is sent
INTENT_GUIDANCE = {
    "hotels": "Start with the cheapest hotel: its name, neighbourhood, booking site, nightly price "
              "and total for the stay. If asked to compare booking sites, compare the site prices given.",
    "nearby": "List the cheapest hotels within 2 km of the place named, with price and distance.",
    "places": "If the traveler asked which neighbourhood is best, start with the rank 1 neighbourhood "
              "and why it ranks well (attractions, hotels within budget, median price). Otherwise "
              "start with the top-ranked places to visit.",
    "outlook": "Name the areas in the list the traveler asked about (most reported incidents, "
               "largest seasonal increase, or fewest), with their averages.",
    "best_month": "Name the top three recommended months with their average temperature and "
                  "average monthly reported incidents.",
}


def answer_instructions(intents):
    lines = [f"- {INTENT_GUIDANCE[i]}" for i in intents if i in INTENT_GUIDANCE]
    return ANSWER_BASE.format(guidance="\n".join(lines))


def answer_data_text(message, details, blocks, notes):
    shown = {k: v for k, v in details.items()
             if k in ("check_in", "nights", "guests", "max_price_per_night", "month")
             and v is not None}
    parts = [f"Traveler request: {message}",
             f"Details: {json.dumps(shown)}"]
    if details.get("month"):
        parts.append(f"Month: {MONTH_NAMES[details['month'] - 1]}")
    for title, table, _ in blocks:
        parts.append(f"\n{title}:\n{_csv(table)}")
    for note in notes:
        parts.append(f"\nNote: {note}")
    return "\n".join(parts)


def handle_message(message, pending=None):
    """
    Returns (response, new_pending).
    response keys: action, text, tables [(title, df)], sources [str],
                   check, fields, details, elapsed_s, api_calls, live_api_calls
    """
    reset_call_log()
    start = time.perf_counter()
    response = {"tables": [], "sources": [], "check": None}

    try:
        result = understand(message, pending or {})
    except LLMUnavailable as exc:
        response.update(action="error", fields=None, details=pending or {},
                        text=("Sorry, the language model service is not responding "
                              f"right now, so I can't read your request. ({exc})"))
        return _finish(response, start), pending or {}

    response.update(action=result["action"], fields=result["extracted"],
                    details=result["details"])

    if result["action"] in ("ask", "decline"):
        response["text"] = result["reply"]
        return _finish(response, start), next_pending(result)

    details = result["details"]
    try:
        blocks, notes = run_tasks(details)
    except (task4_hotels.HotelServiceUnavailable,
            task8_attractions.AttractionServiceUnavailable) as exc:
        response["text"] = str(exc)
        return _finish(response, start), {}

    response["tables"] = [(title, table) for title, table, _ in blocks]
    response["sources"] = list(dict.fromkeys(s for _, _, srcs in blocks for s in srcs))

    if not blocks:
        response["text"] = " ".join(notes) or "I couldn't find results for that request."
        return _finish(response, start), {}

    data_text = answer_data_text(message, details, blocks, notes)
    summary, check = grounded_summary(answer_instructions(details.get("intents") or []),
                                      data_text)
    response["check"] = check
    response["data_text"] = data_text
    if summary:
        response["text"] = summary
    else:
        reason = ("the language model is not responding" if check.get("error")
                  else "the written answer did not pass our number check")
        response["text"] = (" ".join(notes) + " " if notes else "") + \
            f"Here are the results from our data ({reason}, so I'm showing the tables only)."
    return _finish(response, start), {}


def _finish(response, start):
    response["elapsed_s"] = round(time.perf_counter() - start, 2)
    response["api_calls"] = dict(CALL_LOG)
    response["live_api_calls"] = live_call_count()
    return response


# ---------------------------------------------------------------------------
# Command-line chat (optional; the web app is the main interface)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("SafeStay chat (blank line = new conversation, Ctrl+C to quit)")
    pending = {}
    while True:
        message = input("\nYou: ").strip()
        if not message:
            pending = {}
            print("-- new conversation --")
            continue
        response, pending = handle_message(message, pending)
        print(f"\nSafeStay [{response['action']}]: {response['text']}")
        for title, table in response["tables"]:
            print(f"\n{title}\n{table.to_string(index=False)}")
        for s in response["sources"]:
            print("Source:", s)
        print(f"(number check: {response['check']}, {response['elapsed_s']}s, "
              f"API calls: {response['api_calls']})")
