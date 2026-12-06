import os
import re
import requests
from decimal import Decimal

if __package__:
    from .cache_utils import cached_request
else:
    from cache_utils import cached_request

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MAIN_MODEL = "openai/gpt-oss-120b"


def call_groq(system_prompt, user_prompt, json_mode=False,
              refresh=False, max_tokens=4096):

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError("GROQ_API_KEY is missing")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    body = {
        "model": MAIN_MODEL,
        "temperature": 0,
        "reasoning_effort": "low",
        "max_completion_tokens": max_tokens,
        "messages": [
            {
                "role": "system",
                "content": system_prompt
            },
            {
                "role": "user",
                "content": user_prompt
            }
        ]
    }

    if json_mode:
        body["response_format"] = {
            "type": "json_object"
        }

    result = cached_request(
        GROQ_URL,
        headers=headers,
        method="POST",
        json_body=body,
        refresh=refresh,
        cache_group="groq"
    )

    choice = result["data"]["choices"][0]
    content = choice["message"].get("content") or ""

    if not content.strip():
        raise RuntimeError("Empty LLM response")

    if choice.get("finish_reason") == "length":
        raise RuntimeError("LLM response was truncated")

    return {
        "text": content.strip(),
        "source": result["source"],
        "retrieved_at": result["retrieved_at"],
        "model": MAIN_MODEL
    }


def extract_numbers(text):

    pattern = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"

    matches = re.findall(pattern, str(text))

    return {
        Decimal(number.replace(",", ""))
        for number in matches
    }


def validate_numbers(answer, source_data):

    allowed = extract_numbers(source_data)
    generated = extract_numbers(answer)

    unsupported = generated - allowed

    return {
        "passed": len(unsupported) == 0,
        "unsupported_numbers": sorted(
            str(n) for n in unsupported
        )
    }


def grounded_summary(source_data, question):

    system_prompt = (
        "You are SafeStay, a Chicago travel assistant. "
        "Use only the facts supplied in the source data. "
        "Copy numerical values exactly as supplied. "
        "Do not calculate new numbers or round numbers. "
        "Write numerical claims using digits, not words. "
        "Do not invent statistics. "
        "Describe reported incidents, not dangerous areas. "
        "Historical incident counts do not measure visitor safety. "
        "Provide a concise traveler-friendly explanation."
    )

    user_prompt = (
        f"Question:\n{question}\n\n"
        f"Source data:\n{source_data}"
    )

    unsupported = []
    last_source = None

    for attempt in range(2):

        try:
            response = call_groq(
                system_prompt,
                user_prompt
            )

            last_source = response["source"]

        except (requests.RequestException, RuntimeError):
            return {
                "text": "",
                "passed": False,
                "source": "LLM unavailable",
                "unsupported_numbers": []
            }

        check = validate_numbers(
            response["text"],
            source_data
        )

        if check["passed"]:
            return {
                **response,
                "passed": True,
                "unsupported_numbers": []
            }

        unsupported = check["unsupported_numbers"]

        user_prompt = (
            f"Question:\n{question}\n\n"
            f"Source data:\n{source_data}\n\n"
            "The previous explanation failed numerical validation. "
            "Copy numbers exactly from the source, "
            "or explain the results without numerical claims."
        )

    return {
        "text": "",
        "passed": False,
        "source": last_source,
        "unsupported_numbers": unsupported
    }