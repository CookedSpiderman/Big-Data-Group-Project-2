import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from task5_answer import handle_message


def evaluate_request(text, reference_date=None):

    # Every evaluation request starts a fresh conversation
    response, pending = handle_message(text, {})

    if not isinstance(response, dict):
        raise TypeError("Assistant must return a dictionary")

    action = response.get("action", "error")

    if action == "ask":
        action = "follow_up"

    check = response.get("check")

    number_passed = None

    if isinstance(check, bool):
        number_passed = check

    elif isinstance(check, dict):
        number_passed = check.get(
            "passed",
            check.get("number_check_passed")
        )

    if action != "answer":
        number_passed = None

    answer = ""

    for key in ["answer", "text", "message", "reply"]:
        if isinstance(response.get(key), str):
            answer = response[key]
            break

    return {
        "extracted_json": response.get("fields", {}),
        "action": action,
        "number_check_passed": number_passed,
        "answer": answer,
        "live_api_calls": response.get("live_api_calls"),
        "elapsed_s": response.get("elapsed_s")
    }