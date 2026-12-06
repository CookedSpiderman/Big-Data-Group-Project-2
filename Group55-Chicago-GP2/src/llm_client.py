"""
Shared LLM helpers for Tasks 5 and 8.

- call_llm(system, user, json_mode): one Groq chat request (gpt-oss-120b,
  temperature 0), cached through cache_utils like every other API call.
- parse_json_reply(text): JSON from a model reply, tolerating ``` fences.
- number_check(text, source_text): every number in an LLM answer must
  appear in the data we sent it (the Task 2 / 5 / 8 "number check").
- grounded_summary(...): ask for a summary, run the number check, retry
  once naming the unsupported numbers, else return None so the caller can
  show the tables alone.
- counted_request / CALL_LOG: count API calls per request (for Task 7).

Named llm_client.py (not llm_utils.py) so it cannot collide with a file
Dev may push.
"""

import json
import math
import os
import re
import time
from collections import Counter
from pathlib import Path

import cache_utils

ROOT = Path(__file__).resolve().parent.parent

try:  # load GROQ_API_KEY etc. from .env into environment variables
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-120b"


# ---------------------------------------------------------------------------
# API call counting (Task 7: time and number of API calls per request)
# ---------------------------------------------------------------------------

CALL_LOG = Counter()
_original_cached_request = cache_utils.cached_request


def counted_request(*args, **kwargs):
    """Same as cache_utils.cached_request, but counts calls by service."""
    result = _original_cached_request(*args, **kwargs)
    group = kwargs.get("cache_group", "general")
    kind = "live" if result["source"] == "Live API" else "cache"
    CALL_LOG[f"{group}_{kind}"] += 1
    return result


def reset_call_log():
    CALL_LOG.clear()


def live_call_count():
    return sum(v for k, v in CALL_LOG.items() if k.endswith("_live"))


# ---------------------------------------------------------------------------
# Groq
# ---------------------------------------------------------------------------

class LLMUnavailable(RuntimeError):
    pass


def call_llm(system, user, json_mode=False):
    """
    One HTTPS request to Groq's chat endpoint: a system message with the
    rules, a user message with the question and data, temperature 0.
    Returns the reply text. Raises LLMUnavailable after 3 failed tries.
    """
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise LLMUnavailable("GROQ_API_KEY is not set (add it to .env)")

    body = {
        "model": GROQ_MODEL,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "temperature": 0,
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}

    headers = {"Authorization": f"Bearer {api_key}",
               "Content-Type": "application/json"}

    last_error = None
    for attempt in range(3):
        try:
            result = counted_request(GROQ_URL, method="POST", json_body=body,
                                     headers=headers, cache_group="llm")
            return result["data"]["choices"][0]["message"]["content"] or ""
        except Exception as exc:          # rate limit, network, bad reply
            last_error = exc
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status == 400 and "response_format" in body:
                body.pop("response_format")   # retry as plain-text JSON
                continue
            time.sleep(2 * (attempt + 1))     # e.g. 429 rate limit

    raise LLMUnavailable(f"Groq request failed: {last_error}")


def parse_json_reply(text):
    """Parse JSON even if the model wrapped it in ```json fences or prose."""
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    else:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end != -1:
            text = text[start:end + 1]
    return json.loads(text)


# ---------------------------------------------------------------------------
# Number check
# ---------------------------------------------------------------------------

# In the LLM's prose a comma can be a thousands separator ("1,090.5"), but
# only when exactly three digits follow it. In the CSV data we send, commas
# separate columns, so source numbers are read without any commas.
ANSWER_NUMBER_RE = re.compile(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")
SOURCE_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")

# Numbers that are allowed without appearing in the data:
# list positions / counts up to 10 ("top 5", "3 hotels") and the data years.
ALWAYS_ALLOWED = {float(n) for n in range(0, 11)} | {2022.0, 2023.0, 2024.0}


def _numbers(text, pattern):
    values = []
    for match in pattern.findall(text):
        try:
            values.append(float(match.replace(",", "")))
        except ValueError:
            pass
    return values


def _half_up(v, places=0):
    """Everyday rounding (132.5 -> 133), unlike Python's round (132.5 -> 132)."""
    factor = 10 ** places
    return math.floor(v * factor + 0.5) / factor


def number_check(text, source_text):
    """
    Returns the list of numbers in `text` that are not supported by
    `source_text`. A number is supported if it equals a source number,
    or that number rounded to 0, 1 or 2 decimals (so 912.6667 may be
    written as 913, 912.7 or 912.67). Empty list = passed.
    """
    allowed = set(ALWAYS_ALLOWED)
    for v in _numbers(source_text, SOURCE_NUMBER_RE):
        allowed.add(v)
        for places in (0, 1, 2):
            allowed.update({round(v, places), _half_up(v, places)})

    unsupported = []
    for n in _numbers(text, ANSWER_NUMBER_RE):
        if not any(abs(n - a) < 1e-9 for a in allowed):
            unsupported.append(n)
    return unsupported


# ---------------------------------------------------------------------------
# Grounded summary with number check and one retry
# ---------------------------------------------------------------------------

GROUNDING_RULES = """Rules you must follow:
- Use ONLY the data provided in the user message. Do not add facts, places, prices or statistics from your own knowledge.
- Every number you write must appear in the data, copied exactly or rounded to a whole number. Do not calculate new numbers (no differences, percentages or totals that are not in the data).
- Talk about "reported incidents", never "safe", "unsafe", "dangerous" or "crime-ridden". Do not describe any area as quiet, calm, quieter, calmer, rough or lively. Do not tell the traveler to avoid any neighbourhood. Reported incidents are not a measure of risk to a visitor.
- Reported incident counts belong to the whole neighbourhood (community area) for that month, not to a single place or hotel. Say "the neighbourhood averaged ... reported incidents".
- Do not generalise with "all", "every", "each" or "both" unless it is true for every row you refer to. If a value is 0 or empty (for example no hotels within budget), say so plainly.
- Do not add descriptions that are not in the data (no "plenty of culture", "walking distance", "great views").
- Be short, friendly and plain. No tables. No markdown headings."""


def grounded_summary(task_instructions, data_text, max_attempts=2):
    """
    Ask the LLM for a summary of data_text and check every number.
    Returns (summary_or_None, check_info).
      check_info = {"passed": bool, "attempts": n, "unsupported": [...]}
    If no attempt passes, summary is None and the caller shows the tables.
    """
    system = f"{task_instructions}\n\n{GROUNDING_RULES}"
    user = f"Data:\n{data_text}"
    unsupported = []

    for attempt in range(1, max_attempts + 1):
        if unsupported:  # tell the model exactly what failed last time
            user = (f"Data:\n{data_text}\n\nYour previous answer used numbers "
                    f"that are not in the data: {unsupported}. Rewrite it using "
                    f"only numbers that appear in the data.")
        try:
            text = call_llm(system, user).strip()
        except LLMUnavailable as exc:
            return None, {"passed": False, "attempts": attempt,
                          "unsupported": [], "error": str(exc)}

        unsupported = number_check(text, data_text)
        if not unsupported:
            return text, {"passed": True, "attempts": attempt, "unsupported": []}

    return None, {"passed": False, "attempts": max_attempts,
                  "unsupported": unsupported}
