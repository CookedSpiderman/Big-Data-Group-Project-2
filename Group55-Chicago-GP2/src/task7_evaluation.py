import json
import time
import requests
import pandas as pd
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "outputs"

FIELDS = [
    "city",
    "check_in",
    "nights",
    "guests",
    "max_price_per_night",
    "month",
    "preferences"
]


def normalize(value):

    if isinstance(value, str):
        return value.strip().lower()

    if isinstance(value, list):
        return sorted(normalize(v) for v in value)

    return value


def evaluate_system(assistant):

    test_data = json.loads(
        (OUTPUT / "t7_test_cases.json").read_text(
            encoding="utf-8"
        )
    )

    reference_date = test_data["reference_date"]
    results = []

    for case in test_data["cases"]:

        print(f"\n--- Test {case['case_id']} ---")
        print(case["request"])

        expected = case["expected_json"]
        expected_action = case["expected_action"]

        api_calls = 0
        original_send = requests.Session.send

        def counted_send(session, *args, **kwargs):

            nonlocal api_calls
            api_calls += 1

            return original_send(
                session, *args, **kwargs
            )

        start = time.perf_counter()
        error = ""

        try:

            with patch.object(
                requests.Session,
                "send",
                counted_send
            ):

                response = assistant(
                    case["request"],
                    reference_date=reference_date
                )

        except Exception as e:

            error = str(e)

            response = {
                "extracted_json": {},
                "action": "error",
                "number_check_passed": None,
                "answer": ""
            }

        elapsed = time.perf_counter() - start

        actual = response.get("extracted_json", {})

        if not isinstance(actual, dict):
            actual = {}

        actual_action = response.get("action", "error")

        field_matches = {}

        for field in FIELDS:

            field_matches[field] = (
                field in actual and
                normalize(expected[field]) ==
                normalize(actual[field])
            )

        correct_fields = sum(field_matches.values())

        incorrect_fields = [
            field for field in FIELDS
            if not field_matches[field]
        ]

        row = {
            "case_id": case["case_id"],
            "request": case["request"],
            "expected_action": expected_action,
            "actual_action": actual_action,
            "action_correct":
                expected_action == actual_action,
            "correct_fields": correct_fields,
            "total_fields": len(FIELDS),
            "field_accuracy_pct":
                correct_fields / len(FIELDS) * 100,
            "exact_match":
                correct_fields == len(FIELDS),
            "incorrect_fields":
                ", ".join(incorrect_fields),
            "number_check_passed":
                response.get("number_check_passed"),
            "response_time_seconds": round(elapsed, 4),
            "api_calls": (
    		response["live_api_calls"]
    		if response.get("live_api_calls") is not None
    		else api_calls
	    ),
            "expected_json": json.dumps(expected),
            "actual_json": json.dumps(actual),
            "assistant_answer":
                response.get("answer", ""),
            "error": error,
            "manual_review": ""
        }

        results.append(row)

        print("Expected action:", expected_action)
        print("Actual action:", actual_action)
        print("Correct fields:", correct_fields, "/ 7")
        print("Incorrect fields:", incorrect_fields)
        print("Number check:", row["number_check_passed"])
        print("Response time:", round(elapsed, 2))
        print("API calls:", row["api_calls"])

        # Save results after each request
        pd.DataFrame(results).to_csv(
            OUTPUT / "t7_evaluation.csv",
            index=False
        )

    df = pd.DataFrame(results)

    followups = df[
        df["expected_action"] == "follow_up"
    ]

    declines = df[
        df["expected_action"] == "decline"
    ]

    answered = df[
        df["actual_action"] == "answer"
    ]

    checked = answered[
        answered["number_check_passed"].notna()
    ]

    def percentage(series):

        if len(series) == 0:
            return "N/A"

        return round(series.mean() * 100, 2)

    metrics = {
        "Total requests": len(df),
        "Field extraction accuracy (%)":
            round(df["field_accuracy_pct"].mean(), 2),
        "Exact match accuracy (%)":
            percentage(df["exact_match"]),
        "Action accuracy (%)":
            percentage(df["action_correct"]),
        "Follow-up action accuracy (%)":
            percentage(followups["action_correct"]),
        "Decline action accuracy (%)":
            percentage(declines["action_correct"]),
        "Numerical validation rate (%)":
            percentage(checked["number_check_passed"]),
        "Answers missing number checks":
            len(answered) - len(checked),
        "Mean response time (seconds)":
            round(df["response_time_seconds"].mean(), 2),
        "Mean API calls":
            round(df["api_calls"].mean(), 2),
        "Total API calls":
            int(df["api_calls"].sum()),
        "Execution errors":
            int((df["error"] != "").sum())
    }

    print("\n--- FINAL EVALUATION RESULTS ---")

    lines = ["SafeStay Chicago - Task 7 Evaluation", ""]

    for key, value in metrics.items():

        print(f"{key}: {value}")
        lines.append(f"{key}: {value}")

    failures = df[
        (~df["exact_match"]) |
        (~df["action_correct"]) |
        (df["number_check_passed"] == False) |
        (df["error"] != "")
    ]

    lines.append("\nCases requiring review:")

    for _, row in failures.iterrows():

        lines.append(
            f"Case {row['case_id']}: "
            f"incorrect fields={row['incorrect_fields']}, "
            f"action={row['actual_action']}, "
            f"number check={row['number_check_passed']}, "
            f"error={row['error']}"
        )

    (OUTPUT / "t7_metrics.txt").write_text(
        "\n".join(lines),
        encoding="utf-8"
    )

    print("\nEvaluation outputs saved.")

    return df


if __name__ == "__main__":

    from task7_adapter import evaluate_request

    evaluate_system(evaluate_request)