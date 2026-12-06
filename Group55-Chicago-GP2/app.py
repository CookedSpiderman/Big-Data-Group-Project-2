"""
SafeStay web app (Task 5). Run from inside Group55-Chicago-GP2:

    streamlit run app.py

Tabs:
  Assistant           chat (Task 5) over Tasks 2, 4, 6 and 8
  Hotels              Task 4 search (live or cached) and nearby alternatives
  Map                 Task 8 places + hotels on a map, top 10 / top 5 tables
  Incidents & months  Task 2 outlook, Task 6 best months, Task 3 comparison
"""

import calendar
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)                       # cache_utils saves to the relative "cache/" folder
sys.path.insert(0, str(ROOT / "src"))

import task4_hotels                                          # noqa: E402
import task8_attractions                                     # noqa: E402
from task2_outlook import get_monthly_outlook, get_ranked_lists  # noqa: E402
from task5_answer import handle_message, load_best_months    # noqa: E402

MONTHS = list(calendar.month_name)[1:]
OUTPUTS = ROOT / "outputs"

st.set_page_config(page_title="SafeStay Chicago", page_icon="🧭", layout="wide")


# ---------------------------------------------------------------------------
# Session state (survives Streamlit's rerun on every interaction)
# ---------------------------------------------------------------------------

if "messages" not in st.session_state:
    st.session_state.messages = []      # {"role", "content", "tables", "sources", "meta"}
if "pending" not in st.session_state:
    st.session_state.pending = {}       # details collected while a question is open
if "hotel_result" not in st.session_state:
    st.session_state.hotel_result = None


def new_conversation():
    st.session_state.messages = []
    st.session_state.pending = {}


# ---------------------------------------------------------------------------
# Cached loaders (no repeated work on every click)
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner=False)
def cached_outlook(month):
    outlook = get_monthly_outlook(month)
    return outlook, get_ranked_lists(outlook)


@st.cache_data(show_spinner=False)
def cached_places(month, budget):
    return task8_attractions.places_for_month(month, budget, with_summary=False)


@st.cache_data(show_spinner=False)
def cached_hotel_search(check_in, nights, guests, n_hotels):
    return task4_hotels.search_hotels(check_in, nights, guests, n_hotels=n_hotels)


def read_text(path):
    return path.read_text(encoding="utf-8") if path.exists() else None


# ---------------------------------------------------------------------------
# Transcript saving (t5_transcripts.md)
# ---------------------------------------------------------------------------

def save_transcript():
    path = OUTPUTS / "t5_transcripts.md"
    existing = read_text(path) or "# Task 5: Assistant transcripts\n"
    number = existing.count("\n## Conversation ") + 1
    lines = [f"\n## Conversation {number} ({datetime.now():%Y-%m-%d %H:%M})\n"]
    for m in st.session_state.messages:
        if m["role"] == "user":
            lines.append(f"**Traveler:** {m['content']}\n")
            continue
        meta = m.get("meta") or {}
        lines.append(f"**SafeStay** (_{meta.get('action', '')}_): {m['content']}\n")
        for title, table in m.get("tables", []):
            lines.append(f"_{title}_\n\n{task8_attractions.md_table(table)}\n")
        for s in m.get("sources", []):
            lines.append(f"- Source: {s}")
        check = meta.get("check")
        lines.append(f"\n<sub>Number check: "
                     f"{'passed' if check and check.get('passed') else 'n/a' if not check else 'failed'}"
                     f" · {meta.get('elapsed_s')} s · API calls: {meta.get('api_calls')}</sub>\n")
    path.write_text(existing + "\n".join(lines), encoding="utf-8")
    return number


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

with st.sidebar:
    st.title("🧭 SafeStay")
    st.caption("LLM-assisted trip planning for Chicago, built on open city data.")
    if not os.environ.get("GROQ_API_KEY"):
        st.error("GROQ_API_KEY is not set. Add it to the .env file and restart.")
    st.markdown(
        "**Data sources**\n"
        "- Reported incidents: City of Chicago (2022–2024), Spark\n"
        "- Hotel prices: Xotelo (live or cached, with age)\n"
        "- Places: © OpenStreetMap contributors (ODbL)\n"
        "- Temperatures: city_temperature.csv\n"
        "- LLM: openai/gpt-oss-120b on Groq")
    st.caption("Reported incidents describe whole community areas and are not "
               "a measure of risk to a visitor. SafeStay compares prices; it "
               "does not make bookings.")

chat_tab, hotel_tab, map_tab, data_tab = st.tabs(
    ["💬 Assistant", "🏨 Hotels", "🗺️ Map", "📊 Incidents & months"])


# ---------------------------------------------------------------------------
# Assistant (chat)
# ---------------------------------------------------------------------------

def render_message(m):
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        for title, table in m.get("tables", []):
            st.caption(title)
            st.dataframe(table, hide_index=True, width="stretch")
        if m.get("sources"):
            st.caption("Sources: " + " · ".join(m["sources"]))
        meta = m.get("meta")
        if meta:
            check = meta.get("check")
            check_txt = ("number check passed" if check and check.get("passed")
                         else "number check failed, tables shown" if check else "")
            st.caption(" · ".join(x for x in [
                check_txt, f"{meta['elapsed_s']} s",
                f"{meta['live_api_calls']} live API calls"] if x))


with chat_tab:
    c1, c2, _ = st.columns([1, 1, 4])
    c1.button("🔄 New conversation", on_click=new_conversation)
    if c2.button("💾 Save transcript", disabled=not st.session_state.messages):
        n = save_transcript()
        st.success(f"Saved as conversation {n} in outputs/t5_transcripts.md")

    if not st.session_state.messages:
        st.info("Try: *I'm going to Chicago for three nights from 15 July with a "
                "budget of $180 a night. Which areas had more reported incidents "
                "in July, and what is the cheapest hotel in a calmer area?*")

    for m in st.session_state.messages:
        render_message(m)

    if prompt := st.chat_input("Ask about your Chicago trip"):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.spinner("Checking our data (a new hotel search can take about a minute)..."):
            response, st.session_state.pending = handle_message(
                prompt, st.session_state.pending)
        st.session_state.messages.append({
            "role": "assistant", "content": response["text"],
            "tables": response["tables"], "sources": response["sources"],
            "meta": {k: response.get(k) for k in
                     ("action", "check", "elapsed_s", "api_calls", "live_api_calls")},
        })
        st.rerun()


# ---------------------------------------------------------------------------
# Hotels (Task 4)
# ---------------------------------------------------------------------------

with hotel_tab:
    st.subheader("Hotel search")
    with st.form("hotel_form"):
        f1, f2, f3, f4, f5 = st.columns(5)
        check_in = f1.date_input("Check-in", value=date.today() + timedelta(days=30),
                                 min_value=date.today() + timedelta(days=1),
                                 max_value=date.today() + timedelta(days=330))
        nights = f2.number_input("Nights", 1, 30, 2)
        guests = f3.number_input("Guests", 1, 8, 2)
        budget = f4.number_input("Max $/night", 20, 2000, 150, step=10)
        n_hotels = f5.number_input("Hotels to price", 10, 80, 60, step=10)
        live = st.checkbox("Live search (ignore cached prices)", value=False)
        submitted = st.form_submit_button("Search")

    if submitted:
        args = (check_in.isoformat(), int(nights), int(guests), int(n_hotels))
        progress = st.progress(0.0, text="Getting prices...")
        try:
            if live:
                hotels, status = task4_hotels.search_hotels(
                    *args[:3], n_hotels=args[3], refresh=True,
                    progress=lambda i, n: progress.progress(min(i / n, 1.0),
                                                            text=f"Hotels with prices: {i}/{n}"))
                cached_hotel_search.clear()
            else:
                with st.spinner("Searching (instant if cached)..."):
                    hotels, status = cached_hotel_search(*args)
            st.session_state.hotel_result = (hotels, status, int(budget),
                                             check_in.month, args)
        except task4_hotels.HotelServiceUnavailable as exc:
            st.error(str(exc))
        progress.empty()

    if st.session_state.hotel_result:
        hotels, status, budget_used, month, args = st.session_state.hotel_result
        msg = task4_hotels.status_message(status)
        (st.warning if status["api_down"] else st.info)(msg)
        st.caption(f"Hotel list: {status['list_source']} · Prices: Xotelo")

        first, calmer, top5 = task4_hotels.cheapest_options(hotels, budget_used, month)
        top5_names = ", ".join(sorted(task4_hotels.community_area_name(a) for a in top5))
        k1, k2 = st.columns(2)
        for col, label, h in [(k1, "Cheapest within budget", first),
                              (k2, "Cheapest within budget outside the top-5 incident areas", calmer)]:
            with col:
                st.markdown(f"**{label}**")
                if h:
                    st.markdown(f"{h['hotel']} ({h['neighbourhood']}): "
                                f"**${h['cheapest_price_per_night']:.0f}/night** on "
                                f"{h['cheapest_site']}, ${h['total_price']:.0f} total")
                    st.caption(h["price_source"])
                else:
                    st.markdown("None within budget.")
        st.caption(f"Top-5 areas by reported incidents in {MONTHS[month - 1]} "
                   f"(Task 2): {top5_names}")

        flagged = task4_hotels.flag_budget_and_top5(hotels, budget_used, month)
        st.dataframe(flagged.drop(columns=["hotel_key", "price_error"]),
                     hide_index=True, width="stretch")

        st.markdown("**Nearby alternatives (within 2 km, cheapest first)**")
        options = hotels.dropna(subset=["cheapest_price_per_night"])["hotel"].tolist()
        pick = st.selectbox("Pick a hotel", options)
        if pick:
            chosen, near = task4_hotels.nearby_hotels(hotels, pick)
            st.dataframe(near.drop(columns=["chosen_hotel"]), hide_index=True,
                         width="stretch")


# ---------------------------------------------------------------------------
# Map (Task 8)
# ---------------------------------------------------------------------------

with map_tab:
    st.subheader("Places to visit and neighbourhoods")
    m1, m2 = st.columns(2)
    month_name = m1.selectbox("Month", MONTHS, index=6)
    map_budget = m2.number_input("Nightly budget ($)", 20, 2000, 200, step=10)
    month = MONTHS.index(month_name) + 1

    try:
        with st.spinner("Loading places and hotel prices (first time for a month takes a few minutes)..."):
            r = cached_places(month, float(map_budget))
    except (task8_attractions.AttractionServiceUnavailable,
            task4_hotels.HotelServiceUnavailable) as exc:
        st.error(str(exc))
        r = None

    if r:
        hotels = r["hotels"].dropna(subset=["cheapest_price_per_night"])
        top = r["top_places"]
        points = pd.concat([
            pd.DataFrame({"lat": hotels["latitude"], "lon": hotels["longitude"],
                          "color": "#1f77b4", "size": 40}),
            pd.DataFrame({"lat": r["attractions"]["latitude"],
                          "lon": r["attractions"]["longitude"],
                          "color": "#ff7f0e", "size": 40}),
            pd.DataFrame({"lat": top["latitude"], "lon": top["longitude"],
                          "color": "#d62728", "size": 120}),
        ])
        st.map(points, latitude="lat", longitude="lon", color="color", size="size")
        st.caption("🔵 hotels with prices · 🟠 attractions · 🔴 top 10 places  ·  "
                   "Map data © OpenStreetMap contributors (ODbL)")

        t1, t2 = st.columns([3, 2])
        with t1:
            st.markdown(f"**Top 10 places, {month_name}**")
            st.dataframe(top[["rank", "name", "category", "neighbourhood", "has_wikipedia",
                              "area_avg_incidents", "hotels_within_1km",
                              "cheapest_hotel_1km", "cheapest_price_1km", "score"]],
                         hide_index=True, width="stretch")
        with t2:
            st.markdown(f"**Top 5 neighbourhoods (budget ${map_budget}/night)**")
            st.dataframe(r["top_areas"][["rank", "neighbourhood", "attractions",
                                         "avg_incidents", "hotels_in_budget",
                                         "median_price_in_budget", "score"]],
                         hide_index=True, width="stretch")

        info = r["osm_info"]
        hs = r["hotel_status"]
        st.caption(f"Attractions: OpenStreetMap via Overpass ({info['source']}, retrieved "
                   f"{info['retrieved_at'][:16]} UTC). Hotel prices: Xotelo, "
                   f"{task4_hotels.status_message(hs) if hs else ''} "
                   f"Reported incidents: City of Chicago 2022–2024 average for {month_name}.")

        if st.button("✍️ Write a summary of these results"):
            with st.spinner("Asking the LLM and checking every number..."):
                summary, check, _ = task8_attractions.summarise(
                    r["top_places"], r["top_areas"], month, float(map_budget))
            if summary:
                st.success(summary)
                st.caption(f"Number check passed (attempt {check['attempts']}).")
            else:
                st.warning("The summary did not pass the number check, so only the "
                           f"tables are shown. Unsupported numbers: {check.get('unsupported')}")


# ---------------------------------------------------------------------------
# Incidents & best months (Tasks 2, 6, 3)
# ---------------------------------------------------------------------------

with data_tab:
    st.subheader("Monthly neighbourhood outlook (Task 2)")
    o_month = st.selectbox("Month ", MONTHS, index=6, key="outlook_month")
    om = MONTHS.index(o_month) + 1
    outlook, ranked = cached_outlook(om)
    st.caption(f"Citywide average for {o_month}: {outlook['avg_incidents'].sum():,.1f} "
               "reported incidents (2022–2024). Seasonal ratio > 1 means the area has "
               "more reported incidents than its usual month.")
    for list_type, table in ranked.groupby("list_type", sort=False):
        st.markdown(f"**{list_type}**")
        st.dataframe(table.drop(columns=["month", "list_type"]).round(2),
                     hide_index=True, width="stretch")
    summary_md = read_text(OUTPUTS / f"t2_summary_{o_month.lower()}.md")
    if summary_md:
        with st.expander("LLM summary (Task 2, number-checked)"):
            st.markdown(summary_md)

    st.subheader("Best months to visit (Task 6)")
    best = load_best_months()
    if best is not None:
        st.dataframe(best, hide_index=True, width="stretch")
    else:
        st.info("outputs/t6_best_months.csv not found yet.")

    st.subheader("Can an LLM be trusted on incident levels? (Task 3)")
    metrics = read_text(OUTPUTS / "t3_metrics.txt")
    if metrics:
        st.code(metrics)
    comparison = OUTPUTS / "t3_comparison.csv"
    if comparison.exists():
        st.dataframe(pd.read_csv(comparison), hide_index=True, width="stretch")
    if not metrics and not comparison.exists():
        st.info("Task 3 outputs not found yet.")
