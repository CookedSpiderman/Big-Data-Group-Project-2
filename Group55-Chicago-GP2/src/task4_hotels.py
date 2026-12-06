"""
Task 4: Hotel search, cheapest option and nearby alternatives.

Data source: Xotelo (free, no key)
  /api/list  -> hotels in a TripAdvisor location, with coordinates
  /api/rates -> price per room per night from each booking site

Every API call goes through cache_utils.cached_request (cache_group="hotels"),
so responses are saved with their retrieval time and reused.

Run from inside Group55-Chicago-GP2:
  python src/task4_hotels.py                      # defaults, uses cache when present
  python src/task4_hotels.py --refresh --n-hotels 20   # live demo search
"""

import argparse
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from cache_utils import cached_request
from geo_utils import find_community_area, community_area_name, haversine_km
from task2_outlook import get_monthly_outlook

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "outputs"

XOTELO_LIST_URL = "https://data.xotelo.com/api/list"
XOTELO_RATES_URL = "https://data.xotelo.com/api/rates"
CHICAGO_LOCATION_KEY = "g35805"

NEARBY_RADIUS_KM = 2.0


class HotelServiceUnavailable(RuntimeError):
    """Xotelo is down and there is no cached hotel list to fall back to."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def site_column(site_name):
    """'Booking.com' -> 'price_booking_com' (snake_case column name)."""
    slug = re.sub(r"[^a-z0-9]+", "_", site_name.lower()).strip("_")
    return f"price_{slug}"


def age_hours(retrieved_at):
    """Hours since an ISO timestamp (UTC) written by cache_utils."""
    then = datetime.fromisoformat(retrieved_at)
    return (datetime.now(timezone.utc) - then).total_seconds() / 3600


def describe_source(source, retrieved_at):
    """Human label shown next to every price: live, or cached with its age."""
    if source == "Live API":
        return f"Live (retrieved {retrieved_at[:16].replace('T', ' ')} UTC)"
    hours = age_hours(retrieved_at)
    age = f"{hours:.1f} hours" if hours < 48 else f"{hours / 24:.1f} days"
    return f"{source}, {age} old"


# ---------------------------------------------------------------------------
# 1. Hotel list
# ---------------------------------------------------------------------------

def order_candidates(hotels, n_core):
    """
    Decide the order in which hotels are priced.

    1. Core: the first n_core hotels in Xotelo's best_value order. These are
       mostly downtown, which gives the 2 km nearby search plenty of hotels.
    2. Spread: every other hotel, round-robin across community areas (best
       hotel in each area, then second-best in each area, ...). This adds
       hotels outside the Task 2 top-5 areas so a "calmer area" option exists.

    search_hotels() walks this order until it has enough priced hotels.
    """
    hotels = hotels.copy()
    hotels["list_rank"] = range(len(hotels))                 # Xotelo order
    core = hotels.head(n_core)
    rest = hotels.iloc[n_core:].copy()
    rest["area_rank"] = rest.groupby("community_area").cumcount()
    rest = rest.sort_values(["area_rank", "list_rank"]).drop(columns="area_rank")
    ordered = pd.concat([core, rest])
    return ordered.drop(columns="list_rank").reset_index(drop=True)


def fetch_hotel_list(n_hotels=60, refresh=False):
    """
    Returns every Xotelo hotel inside Chicago, ordered by order_candidates(),
    plus a dict describing where the list came from.

    One Xotelo call returns up to 100 hotels. We page through the whole
    Chicago list (about 5 calls, cached after the first run) and drop
    listings outside the 77 community areas.
    """
    rows = []
    offset = 0
    meta = None

    while True:
        try:
            result = cached_request(
                XOTELO_LIST_URL,
                params={
                    "location_key": CHICAGO_LOCATION_KEY,
                    "limit": 100,
                    "offset": offset,
                    "sort": "best_value",
                },
                refresh=refresh,
                cache_group="hotels",
            )
        except Exception as exc:
            if rows:       # later page failed: use the pages we already have
                break
            raise HotelServiceUnavailable(
                "The Xotelo hotel service is not responding and no saved "
                "hotel list is available, so hotel search cannot run right now."
            ) from exc
        meta = meta or {"source": result["source"],
                        "retrieved_at": result["retrieved_at"]}

        payload = result["data"]
        if payload.get("error"):
            raise RuntimeError(f"Xotelo list error: {payload['error']}")

        listing = payload["result"]["list"]
        if not listing:
            break  # no more pages

        for h in listing:
            geo = h.get("geo") or {}
            lat, lon = geo.get("latitude"), geo.get("longitude")
            area = find_community_area(lat, lon)
            if area is None:
                continue  # outside Chicago's 77 community areas

            rows.append({
                "hotel": h["name"],
                "hotel_key": h["key"],
                "latitude": float(lat),
                "longitude": float(lon),
                "community_area": int(area),
                "neighbourhood": community_area_name(area),
                "rating": (h.get("review_summary") or {}).get("rating"),
            })

        offset += 100
        if offset >= payload["result"]["total_count"]:
            break

    hotels = pd.DataFrame(rows).drop_duplicates("hotel_key")
    meta["hotels_in_chicago"] = len(hotels)
    meta["areas_with_hotels"] = hotels["community_area"].nunique()
    return order_candidates(hotels, n_core=n_hotels // 2), meta


# ---------------------------------------------------------------------------
# 2. Prices by booking site
# ---------------------------------------------------------------------------

def fetch_rates(hotel_key, check_in, check_out, guests, refresh=False):
    """
    Returns (rates, source, retrieved_at, error) for one hotel.
    rates = list of {"site": "Booking.com", "price_per_night": 237.0}
    If the API is down and nothing is cached, rates is empty and error is set.
    """
    try:
        result = cached_request(
            XOTELO_RATES_URL,
            params={
                "hotel_key": hotel_key,
                "chk_in": check_in,
                "chk_out": check_out,
                "adults": guests,
                "rooms": 1,
                "currency": "USD",
            },
            refresh=refresh,
            cache_group="hotels",
        )
    except Exception as exc:  # API down and no cached copy
        return [], "Unavailable", None, str(exc)

    payload = result["data"]
    if payload.get("error"):
        return [], result["source"], result["retrieved_at"], str(payload["error"])

    rates = []
    for r in (payload.get("result") or {}).get("rates") or []:
        if r.get("rate"):
            rates.append({"site": r["name"],
                          "price_per_night": float(r["rate"])})

    return rates, result["source"], result["retrieved_at"], None


def search_hotels(check_in, nights, guests, n_hotels=60, refresh=False,
                  progress=None):
    """
    Full Task 4 search. Returns (hotels_df, status).

    hotels_df: one row per hotel with a price column per booking site,
               cheapest_site, cheapest_price_per_night, total_price,
               retrieved_at, price_source.
    status:    counts of live / cached / failed price lookups, used to tell
               the user when the API is down and how old cached prices are.

    progress:  optional callback(priced_so_far, n_hotels) for a progress bar.

    Walks the candidate order until n_hotels hotels have prices. Hotels
    with no rates for these dates are kept (price columns empty) but do not
    count. Stops early after MAX_CONSECUTIVE_FAILURES unreachable hotels so a
    hung API cannot freeze the app.
    """
    MAX_CONSECUTIVE_FAILURES = 3

    check_in_date = date.fromisoformat(check_in)
    check_out = (check_in_date + timedelta(days=nights)).isoformat()

    candidates, list_meta = fetch_hotel_list(n_hotels, refresh=refresh)

    records = []
    sources = []
    priced = 0
    consecutive_failures = 0

    for h in candidates.itertuples(index=False):
        if priced >= n_hotels or len(records) >= 2 * n_hotels:
            break
        if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
            break  # API is down and these hotels are not cached

        rates, source, retrieved_at, error = fetch_rates(
            h.hotel_key, check_in, check_out, guests, refresh=refresh)
        sources.append(source)
        consecutive_failures = consecutive_failures + 1 if source == "Unavailable" else 0
        priced += bool(rates)

        if progress:
            progress(priced, n_hotels)

        row = h._asdict()
        row.update({
            "check_in": check_in,
            "check_out": check_out,
            "nights": nights,
            "guests": guests,
        })

        for r in rates:
            row[site_column(r["site"])] = r["price_per_night"]

        if rates:
            cheapest = min(rates, key=lambda r: r["price_per_night"])
            row["cheapest_site"] = cheapest["site"]
            row["cheapest_price_per_night"] = cheapest["price_per_night"]
            row["total_price"] = cheapest["price_per_night"] * nights
            row["n_sites"] = len(rates)
        else:
            row["cheapest_site"] = None
            row["cheapest_price_per_night"] = None
            row["total_price"] = None
            row["n_sites"] = 0

        row["retrieved_at"] = retrieved_at
        row["price_source"] = (describe_source(source, retrieved_at)
                               if retrieved_at else "Unavailable")
        row["price_error"] = error
        records.append(row)

    df = pd.DataFrame(records)

    # Put the per-site price columns together, after the hotel details
    site_cols = sorted(c for c in df.columns if c.startswith("price_")
                       and c not in ("price_source", "price_error"))
    front = ["hotel", "hotel_key", "latitude", "longitude",
             "community_area", "neighbourhood", "rating",
             "check_in", "check_out", "nights", "guests"]
    back = ["cheapest_site", "cheapest_price_per_night", "total_price",
            "n_sites", "retrieved_at", "price_source", "price_error"]
    df = df[front + site_cols + back]

    cached_times = [r["retrieved_at"] for r in records
                    if r["retrieved_at"] and not str(r["price_source"]).startswith("Live")]

    status = {
        "hotels": len(df),
        "with_prices": int(df["cheapest_price_per_night"].notna().sum()),
        "live": sources.count("Live API"),
        "cached": sources.count("Cache"),
        "cache_fallback": sources.count("Cache (API unavailable)"),
        "failed": sources.count("Unavailable"),
        "oldest_cached_hours": (round(max(age_hours(t) for t in cached_times), 1)
                                if cached_times else None),
        "list_source": describe_source(list_meta["source"],
                                       list_meta["retrieved_at"]),
        "hotels_in_chicago": list_meta["hotels_in_chicago"],
        "areas_with_hotels": list_meta["areas_with_hotels"],
        "areas_sampled": int(df["community_area"].nunique()),
    }
    status["api_down"] = status["cache_fallback"] + status["failed"] > 0
    status["stopped_early"] = consecutive_failures >= MAX_CONSECUTIVE_FAILURES
    return df, status


def status_message(status):
    """One-line explanation of where prices came from, for the user."""
    parts = [f"{status['with_prices']} of {status['hotels']} hotels checked "
             f"have prices for these dates."]
    if status["live"]:
        parts.append(f"{status['live']} fetched live from Xotelo.")
    if status["cached"]:
        parts.append(f"{status['cached']} from our saved cache "
                     f"(oldest {status['oldest_cached_hours']} h old).")
    if status["api_down"]:
        parts.append(
            "Xotelo did not respond for some hotels: "
            f"{status['cache_fallback']} fell back to cached prices "
            f"(oldest {status['oldest_cached_hours']} h old), "
            f"{status['failed']} have no price.")
    if status.get("stopped_early"):
        parts.append("Stopped checking more hotels because Xotelo is not "
                     "responding; showing what is cached.")
    return " ".join(parts)


# ---------------------------------------------------------------------------
# 3. Cheapest options
# ---------------------------------------------------------------------------

def top5_incident_areas(month):
    """Community areas in Task 2's top-5 'most reported incidents' list."""
    outlook = get_monthly_outlook(month)  # already sorted, most first
    return set(outlook.head(5)["community_area"].astype(int))


def cheapest_options(hotels, max_price_per_night, month):
    """
    Returns (cheapest_in_budget, cheapest_outside_top5, top5_areas).
    Each is a one-row dict or None if nothing fits the budget.
    """
    top5 = top5_incident_areas(month)

    priced = hotels.dropna(subset=["cheapest_price_per_night"])
    in_budget = priced[priced["cheapest_price_per_night"] <= max_price_per_night]
    in_budget = in_budget.sort_values(["cheapest_price_per_night", "hotel"])

    outside = in_budget[~in_budget["community_area"].isin(top5)]

    first = in_budget.iloc[0].to_dict() if len(in_budget) else None
    calmer = outside.iloc[0].to_dict() if len(outside) else None
    return first, calmer, top5


def flag_budget_and_top5(hotels, max_price_per_night, month):
    """Adds within_budget and in_top5_incident_area columns."""
    top5 = top5_incident_areas(month)
    out = hotels.copy()
    out["within_budget"] = out["cheapest_price_per_night"] <= max_price_per_night
    out["in_top5_incident_area"] = out["community_area"].isin(top5)
    return out


# ---------------------------------------------------------------------------
# 4. Nearby alternatives
# ---------------------------------------------------------------------------

def find_hotel(hotels, name_or_key):
    """Match a hotel by key, exact name, or case-insensitive partial name."""
    s = str(name_or_key).strip().lower()
    match = hotels[(hotels["hotel_key"].str.lower() == s)
                   | (hotels["hotel"].str.lower() == s)]
    if match.empty:
        match = hotels[hotels["hotel"].str.lower().str.contains(s, regex=False)]
    return match.iloc[0] if len(match) else None


def nearby_hotels(hotels, name_or_key, radius_km=NEARBY_RADIUS_KM):
    """
    Every other hotel within radius_km of the chosen hotel, with its cheapest
    price, distance and neighbourhood, cheapest first. Hotels without a price
    are listed last.
    """
    chosen = find_hotel(hotels, name_or_key)
    if chosen is None:
        raise ValueError(f"No hotel matching '{name_or_key}'")

    others = hotels[hotels["hotel_key"] != chosen["hotel_key"]].copy()
    others["distance_km"] = others.apply(
        lambda r: haversine_km(chosen["latitude"], chosen["longitude"],
                               r["latitude"], r["longitude"]),
        axis=1,
    )

    near = others[others["distance_km"] <= radius_km].copy()
    near = near.sort_values(["cheapest_price_per_night", "distance_km"],
                            na_position="last")
    near.insert(0, "chosen_hotel", chosen["hotel"])
    near["distance_km"] = near["distance_km"].round(2)

    cols = ["chosen_hotel", "hotel", "neighbourhood", "community_area",
            "distance_km", "cheapest_site", "cheapest_price_per_night",
            "total_price", "price_source"]
    return chosen, near[cols].reset_index(drop=True)


# ---------------------------------------------------------------------------
# Command line: writes t4_hotels.csv and t4_nearby.csv
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Task 4 hotel search")
    parser.add_argument("--check-in", default="2027-03-12")
    parser.add_argument("--nights", type=int, default=2)
    parser.add_argument("--guests", type=int, default=2)
    parser.add_argument("--budget", type=float, default=150)
    parser.add_argument("--n-hotels", type=int, default=60)
    parser.add_argument("--refresh", action="store_true",
                        help="force live API calls instead of the cache")
    parser.add_argument("--nearby", nargs="*", default=None,
                        help="hotel names/keys for t4_nearby.csv")
    args = parser.parse_args()

    check_in = date.fromisoformat(args.check_in)
    if not (date.today() < check_in <= date.today() + timedelta(days=330)):
        raise SystemExit("Check-in must be in the future and within ~11 months")

    month = check_in.month

    def show(priced, n):
        print(f"\r  hotels with prices: {priced}/{n}", end="", flush=True)

    print(f"Searching {args.n_hotels} hotels, {args.check_in}, "
          f"{args.nights} nights, {args.guests} guests ...")
    try:
        hotels, status = search_hotels(args.check_in, args.nights, args.guests,
                                       args.n_hotels, args.refresh, progress=show)
    except HotelServiceUnavailable as exc:
        raise SystemExit(f"\n{exc}")
    print("\n" + status_message(status))
    print("Hotel list:", status["list_source"])
    print(f"{status['hotels_in_chicago']} Xotelo hotels inside Chicago across "
          f"{status['areas_with_hotels']} community areas; checked "
          f"{status['hotels']} hotels in {status['areas_sampled']} areas, "
          f"{status['with_prices']} with prices")

    hotels = flag_budget_and_top5(hotels, args.budget, month)
    OUTPUT_DIR.mkdir(exist_ok=True)
    hotels.to_csv(OUTPUT_DIR / "t4_hotels.csv", index=False)
    print(f"Saved t4_hotels.csv ({len(hotels)} hotels)")

    first, calmer, top5 = cheapest_options(hotels, args.budget, month)
    top5_names = sorted(community_area_name(a) for a in top5)
    print(f"\nBudget ${args.budget:.0f}/night. Task 2 top-5 areas for "
          f"month {month}: {', '.join(top5_names)}")

    for label, h in [("Cheapest in budget", first),
                     ("Cheapest in budget outside top-5 areas", calmer)]:
        if h:
            print(f"  {label}: {h['hotel']} ({h['neighbourhood']}) "
                  f"${h['cheapest_price_per_night']:.0f}/night on "
                  f"{h['cheapest_site']}, ${h['total_price']:.0f} total "
                  f"[{h['price_source']}]")
        else:
            print(f"  {label}: none within budget")

    # Nearby tables for at least two hotels
    picks = args.nearby or [h["hotel_key"] for h in (first, calmer) if h]
    picks = list(dict.fromkeys(picks))  # de-duplicate, keep order
    if len(picks) < 2:  # the assignment needs at least two chosen hotels
        priced = hotels.dropna(subset=["cheapest_price_per_night"])
        extra = [k for k in priced.sort_values("cheapest_price_per_night")["hotel_key"]
                 if k not in picks]
        picks += extra[:2 - len(picks)]

    tables = []
    for pick in picks:
        chosen, near = nearby_hotels(hotels, pick)
        tables.append(near)
        print(f"\nWithin {NEARBY_RADIUS_KM:.0f} km of {chosen['hotel']}: "
              f"{len(near)} hotels")
        print(near.head(5)[["hotel", "distance_km", "cheapest_price_per_night",
                            "neighbourhood"]].to_string(index=False))

    pd.concat(tables, ignore_index=True).to_csv(
        OUTPUT_DIR / "t4_nearby.csv", index=False)
    print("\nSaved t4_nearby.csv")


if __name__ == "__main__":
    main()
