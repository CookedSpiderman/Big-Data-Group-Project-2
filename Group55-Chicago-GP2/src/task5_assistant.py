"""
Task 5 (part 1): understand the request.

Flow for every user message:
  1. LLM call #1 (Groq, openai/gpt-oss-120b, temperature 0) turns the message
     into JSON, given the details already collected in this conversation.
  2. Code validates the JSON (types, ranges, dates) and merges it with the
     details collected so far.
  3. Code decides the action:
       decline -> the request is about another city or an unsupported topic
       ask     -> a field this kind of request needs is missing or unclear
       answer  -> everything needed is present (part 2 runs Tasks 2/4/6/8)

Follow-up questions and declines are written by code from templates, not by
the LLM, so they are predictable and contain no invented facts.

Command-line test:  python src/task5_assistant.py
"""

import json
import time
from datetime import date, timedelta

from llm_client import (CALL_LOG, LLMUnavailable, call_llm, parse_json_reply,
                        reset_call_log)

SUPPORTED_CITY = "Chicago"
MAX_DAYS_AHEAD = 330          # Xotelo only prices dates that can be booked

INTENTS = ["outlook", "hotels", "nearby", "best_month", "places", "out_of_scope"]

# Which fields each kind of request needs before we can answer
REQUIRED = {
    "outlook": ["month"],
    "hotels": ["check_in", "nights"],
    "nearby": ["near", "check_in", "nights"],
    "best_month": [],
    "places": ["month"],
}

MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]


# ---------------------------------------------------------------------------
# LLM call #1: message -> JSON
# ---------------------------------------------------------------------------

EXTRACT_SYSTEM = """You extract trip-planning details from a traveler's message for SafeStay, an assistant that ONLY covers Chicago.
Return ONE JSON object and nothing else, with exactly these keys:

{
  "intents": list of zero or more of:
      "outlook"     - which areas had more or fewer reported incidents in a month
      "hotels"      - find hotels, cheapest hotel, compare prices or booking sites
      "nearby"      - hotels near a specific hotel or place
      "best_month"  - best month to visit
      "places"      - places to visit, attractions, best neighbourhoods to stay in or explore
      "out_of_scope"- anything else (another city, flights, weather forecasts, making a reservation or payment, unrelated topics)
  "city": city named by the traveler, or null if none named,
  "check_in": check-in date as YYYY-MM-DD, or null,
  "nights": number of nights as an integer, or null,
  "guests": number of guests as an integer, or null,
  "max_price_per_night": nightly budget in USD as a number, or null,
  "month": month of travel as an integer 1-12, or null,
  "near": name of the hotel or place the traveler wants to stay near, or null,
  "preferences": list of short strings for other wishes (e.g. "museums", "compare Booking.com and Agoda", "cheapest 3 hotels"), or [],
  "out_of_scope_reason": short reason if intents contains "out_of_scope", else null
}

Rules:
- Use only what the traveler said or what is already in "Details so far". Never invent a value. If something is unclear, use null.
- Keep values from "Details so far" unless the new message changes them.
- Resolve relative dates ("next weekend", "12 March", "next month") using today's date. A date without a year means the next future occurrence.
- "next month" or "in July" without a day gives a month but NOT a check_in date.
- "Two adults" means guests = 2. "$150 a night" means max_price_per_night = 150.
- If check-in and check-out dates are given, compute nights.
- A message that only answers a previous question (e.g. "March 12 for 2 nights") keeps the earlier intents.
"""


def extract_fields(message, details_so_far):
    """LLM call #1. Returns the raw dict the model produced."""
    today = date.today()
    user = (f"Today's date: {today.isoformat()} ({today.strftime('%A')})\n"
            f"Details so far: {json.dumps(details_so_far)}\n"
            f"Traveler's new message: {message}")
    reply = call_llm(EXTRACT_SYSTEM, user, json_mode=True)
    return parse_json_reply(reply)


# ---------------------------------------------------------------------------
# Validation in code
# ---------------------------------------------------------------------------

def _int_or_none(value, low, high):
    """Accept ints, floats like 2.0, or numeric strings; reject out of range."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).replace("$", "").replace(",", ""))
    except ValueError:
        return None
    if not number.is_integer() or not low <= number <= high:
        return None
    return int(number)


def validate_fields(raw):
    """
    Check every field's type and range. Bad values become None (and are
    reported in `problems`) so the assistant asks again instead of guessing.
    Returns (clean_fields, problems).
    """
    problems = []
    clean = {}

    intents = raw.get("intents") or []
    if isinstance(intents, str):
        intents = [intents]
    clean["intents"] = [i for i in intents if i in INTENTS]

    city = raw.get("city")
    clean["city"] = city.strip() if isinstance(city, str) and city.strip() else None

    # check_in: real date, in the future, within about 11 months
    clean["check_in"] = None
    if raw.get("check_in"):
        try:
            d = date.fromisoformat(str(raw["check_in"]))
            if d <= date.today():
                problems.append("check_in_past")
            elif d > date.today() + timedelta(days=MAX_DAYS_AHEAD):
                problems.append("check_in_too_far")
            else:
                clean["check_in"] = d.isoformat()
        except ValueError:
            problems.append("check_in_invalid")

    clean["nights"] = _int_or_none(raw.get("nights"), 1, 30)
    clean["guests"] = _int_or_none(raw.get("guests"), 1, 8)
    clean["month"] = _int_or_none(raw.get("month"), 1, 12)

    budget = raw.get("max_price_per_night")
    try:
        budget = float(str(budget).replace("$", "").replace(",", "")) if budget is not None else None
        clean["max_price_per_night"] = budget if budget and 10 <= budget <= 5000 else None
    except ValueError:
        clean["max_price_per_night"] = None

    near = raw.get("near")
    clean["near"] = near.strip() if isinstance(near, str) and near.strip() else None

    prefs = raw.get("preferences") or []
    clean["preferences"] = [str(p) for p in prefs] if isinstance(prefs, list) else [str(prefs)]

    reason = raw.get("out_of_scope_reason")
    clean["out_of_scope_reason"] = reason if isinstance(reason, str) else None

    for key in ("nights", "guests", "month", "max_price_per_night"):
        if raw.get(key) is not None and clean[key] is None:
            problems.append(f"{key}_invalid")

    return clean, problems


def merge_details(previous, new):
    """New non-empty values overwrite old ones; everything else is kept."""
    merged = dict(previous)
    for key, value in new.items():
        if value not in (None, [], ""):
            merged[key] = value
    # A check-in date fixes the month
    if merged.get("check_in"):
        merged["month"] = date.fromisoformat(merged["check_in"]).month
    return merged


# ---------------------------------------------------------------------------
# Decide: decline, ask, or answer
# ---------------------------------------------------------------------------

def is_supported_city(city):
    return city is None or SUPPORTED_CITY.lower() in city.lower()


FOLLOW_UP = {
    "month": "Which month are you planning to visit?",
    "check_in": "What is your check-in date?",
    "nights": "How many nights will you stay?",
    "near": "Which hotel or place would you like to stay near?",
}

PROBLEM_TEXT = {
    "check_in_past": "That check-in date is in the past.",
    "check_in_too_far": "Hotel prices are only available for dates within about 11 months.",
    "check_in_invalid": "I couldn't read that check-in date.",
    "nights_invalid": "The number of nights should be between 1 and 30.",
    "guests_invalid": "I can search for 1 to 8 guests in one room.",
    "month_invalid": "I couldn't tell which month you mean.",
    "max_price_per_night_invalid": "I couldn't read that nightly budget.",
}


def decide(details, problems):
    """
    Returns (action, text, missing).
      action: "decline" | "ask" | "answer"
    """
    intents = details.get("intents") or []

    if not is_supported_city(details.get("city")):
        return ("decline",
                f"Sorry, SafeStay only covers {SUPPORTED_CITY}, so I can't help "
                f"with {details['city']}. I can help you plan a stay in "
                f"{SUPPORTED_CITY}: reported incidents by month, hotel prices, "
                f"places to visit, and the best months to go.", [])

    if "out_of_scope" in intents and len(intents) == 1:
        reason = details.get("out_of_scope_reason") or "that topic"
        return ("decline",
                f"Sorry, I can't help with {reason}. I can tell you which "
                f"{SUPPORTED_CITY} areas had more or fewer reported incidents in "
                f"a month, find and compare hotel prices (I don't make "
                f"bookings), suggest places to visit, and the best months to go.",
                [])

    useful = [i for i in intents if i != "out_of_scope"]
    if not useful:
        return ("ask",
                "I can help with reported incidents by area and month, hotel "
                "prices in Chicago, nearby hotels, places to visit and the best "
                "months to visit. What would you like to know?", [])

    missing = []
    for intent in useful:
        for field in REQUIRED[intent]:
            if not details.get(field) and field not in missing:
                missing.append(field)

    if missing or problems:
        notes = [PROBLEM_TEXT[p] for p in problems if p in PROBLEM_TEXT]
        questions = [FOLLOW_UP[f] for f in missing]
        if details.get("month") and "check_in" in missing:
            questions[questions.index(FOLLOW_UP["check_in"])] = (
                f"What exact check-in date in {MONTH_NAMES[details['month'] - 1]}?")
        return "ask", " ".join(notes + questions), missing

    return "answer", None, []


def understand(message, pending_details):
    """
    Full part-1 pipeline for one message.

    pending_details: details collected so far, but ONLY while we are waiting
    for the answer to one of our follow-up questions. After an answer or a
    decline the caller passes {} (see next_pending), so a new request never
    silently inherits dates or a budget from an earlier, finished request.

    Returns dict: action, reply (for ask/decline), details (merged),
                  extracted (validated fields from this message), problems.
    """
    details_so_far = pending_details or {}
    raw = extract_fields(message, details_so_far)
    clean, problems = validate_fields(raw)
    details = merge_details(details_so_far, clean)
    # Intents from this message replace the old ones only if it named some
    if not clean["intents"]:
        details["intents"] = details_so_far.get("intents", [])
    action, reply, missing = decide(details, problems)
    return {"action": action, "reply": reply, "details": details,
            "extracted": clean, "problems": problems, "missing": missing}


def next_pending(result):
    """Details to carry into the next message: only while a question is open."""
    return result["details"] if result["action"] == "ask" else {}


# ---------------------------------------------------------------------------
# Command-line test loop
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("SafeStay extraction test. Type a request (blank line = new conversation, Ctrl+C to quit).")
    pending = {}
    while True:
        message = input("\nYou: ").strip()
        if not message:
            pending = {}
            print("-- new conversation --")
            continue
        reset_call_log()
        start = time.perf_counter()
        try:
            result = understand(message, pending)
        except LLMUnavailable as exc:
            print("LLM unavailable:", exc)
            continue
        pending = next_pending(result)
        print("Fields:", json.dumps(result["extracted"]))
        print("Details used:", json.dumps({k: v for k, v in result["details"].items()
                                           if v not in (None, [])}))
        print("Action:", result["action"], "| missing:", result["missing"],
              "| problems:", result["problems"])
        if result["reply"]:
            print("Assistant:", result["reply"])
        print(f"({time.perf_counter() - start:.1f}s, calls: {dict(CALL_LOG)})")
