import os
import json
import math
import pandas as pd
from pathlib import Path
from cache_utils import cached_request
from llm_utils import call_groq, MAIN_MODEL

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "outputs"

GEMINI_MODEL = "gemini-3.8-flash"

GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    + GEMINI_MODEL + ":generateContent"
)


def call_gemini(system_prompt, user_prompt):

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing")

    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json"
    }

    body = {
        "systemInstruction": {
            "parts": [{"text": system_prompt}]
        },
        "contents": [
            {
                "role": "user",
                "parts": [{"text": user_prompt}]
            }
        ],
        "generationConfig": {
            "temperature": 0,
            "maxOutputTokens": 8192,
            "responseMimeType": "application/json"
        }
    }

    result = cached_request(
        GEMINI_URL,
        headers=headers,
        method="POST",
        json_body=body,
        cache_group="gemini"
    )

    candidate = result["data"]["candidates"][0]

    if candidate.get("finishReason") != "STOP":
        raise RuntimeError(
            "Gemini response did not finish normally"
        )

    content = "".join(
        part.get("text", "")
        for part in candidate["content"]["parts"]
        if not part.get("thought", False)
    )

    return {
        "text": content,
        "source": result["source"],
        "retrieved_at": result["retrieved_at"],
        "model": GEMINI_MODEL
    }


# Calculate actual historical averages
df = pd.read_csv(
    OUTPUT / "neighbourhood_month.csv"
)

actual = df.groupby(
    ["community_area", "neighbourhood"]
)["total_incidents"].mean().reset_index()

actual = actual.rename(columns={
    "total_incidents": "actual_monthly_avg"
})

actual = actual.sort_values(
    "community_area"
).reset_index(drop=True)

assert len(actual) == 77

expected_names = set(actual["neighbourhood"])

system_prompt = (
    "You are participating in an experiment comparing "
    "LLM estimates against historical reported incident data. "
    "Do not use external tools or web searches. "
    "The rating represents relative reported incident volume, "
    "not personal safety or danger. "
    "Return only a valid JSON object."
)


def build_prompt(grounded):

    instructions = (
        "Estimate the average monthly number of reported "
        "police incidents for every supplied Chicago community "
        "area during 2022-2024.\n"
        "Assign an integer rating from 1 to 5, "
        "where 1 represents very low relative incident volume "
        "and 5 represents very high relative incident volume.\n"
        "Include every supplied community area exactly once.\n"
        "Preserve the exact neighborhood names.\n"
        "Estimates must be nonnegative numbers.\n"
        "Use this JSON structure:\n"
        '{"areas":[{"neighbourhood":"Example",'
        '"rating":3,"estimated_incidents":120.5}]}\n'
    )

    if grounded:
        source = actual[
            ["neighbourhood", "actual_monthly_avg"]
        ].round(4).to_csv(index=False)

        return (
            instructions +
            "\nUse the following actual historical averages "
            "as your source of information:\n" + source
        )

    return (
        instructions +
        "\nNo actual incident statistics are provided. "
        "Use your own knowledge to make estimates. "
        "These are unverified estimates.\n\n"
        "Community areas:\n" +
        "\n".join(actual["neighbourhood"])
    )


def validate_response(text):

    parsed = json.loads(text)

    if not isinstance(parsed, dict):
        raise ValueError("Response must be a JSON object")

    rows = parsed.get("areas")

    if not isinstance(rows, list):
        raise ValueError("Missing areas list")

    valid = {}
    invented = []
    duplicates = []
    invalid = []
    seen = set()

    for row in rows:

        if not isinstance(row, dict):
            invalid.append(str(row))
            continue

        name = row.get("neighbourhood")
        rating = row.get("rating")
        estimate = row.get("estimated_incidents")

        if not isinstance(name, str):
            invalid.append(str(row))
            continue

        if name not in expected_names:
            invented.append(name)
            continue

        if name in seen:
            duplicates.append(name)

        seen.add(name)

        rating_ok = (
            type(rating) is int and 1 <= rating <= 5
        )

        estimate_ok = (
            type(estimate) in [int, float]
            and math.isfinite(estimate)
            and estimate >= 0
        )

        if not rating_ok or not estimate_ok:
            invalid.append(name)
            continue

        if name not in valid:
            valid[name] = {
                "neighbourhood": name,
                "rating": rating,
                "estimated_incidents": estimate
            }

    missing = sorted(expected_names - set(valid))

    return (
        list(valid.values()),
        {
            "missing": missing,
            "invented": invented,
            "duplicates": duplicates,
            "invalid": invalid
        }
    )


def calculate_metrics(rows, problems):

    estimates = pd.DataFrame(
        rows,
        columns=[
            "neighbourhood",
            "rating",
            "estimated_incidents"
        ]
    )

    comparison = actual.merge(
        estimates,
        on="neighbourhood",
        how="left"
    )

    matched = comparison.dropna(
        subset=["rating", "estimated_incidents"]
    ).copy()

    comparison["absolute_percentage_error"] = (
        abs(
            comparison["estimated_incidents"] -
            comparison["actual_monthly_avg"]
        ) / comparison["actual_monthly_avg"] * 100
    )

    # Spearman = Pearson correlation of ranks
    correlation = matched["rating"].rank().corr(
        matched["actual_monthly_avg"].rank()
    )

    actual_top5 = set(
        actual.sort_values(
            ["actual_monthly_avg", "community_area"],
            ascending=[False, True]
        ).head(5)["neighbourhood"]
    )

    predicted_top5 = set(
        matched.sort_values(
            ["estimated_incidents", "community_area"],
            ascending=[False, True]
        ).head(5)["neighbourhood"]
    )

    overlap = len(actual_top5 & predicted_top5)

    metrics = {
        "valid_neighbourhoods": len(matched),
        "spearman_correlation": correlation,
        "top5_overlap": overlap,
        "top5_overlap_pct": overlap / 5 * 100,
        "median_percentage_error":
            comparison["absolute_percentage_error"].median(),
        "missing_count": len(problems["missing"]),
        "invented_count": len(problems["invented"]),
        "duplicate_count": len(problems["duplicates"]),
        "invalid_count": len(problems["invalid"]),
        "schema_passed": not any(problems.values())
    }

    return comparison, metrics


def run_experiment():

    raw_answers = []
    comparison_tables = []
    metric_rows = []

    models = [
        (MAIN_MODEL, call_groq),
        (GEMINI_MODEL, call_gemini)
    ]

    # Run both ungrounded experiments before grounded ones
    for grounded in [False, True]:

        condition = (
            "grounded" if grounded else "ungrounded"
        )

        for model, caller in models:

            print(f"\n--- {model} | {condition} ---")

            prompt = build_prompt(grounded)

            entry = {
                "model": model,
                "condition": condition,
                "system_prompt": system_prompt,
                "user_prompt": prompt
            }

            try:

                if model == MAIN_MODEL:
                    response = caller(
                        system_prompt,
                        prompt,
                        json_mode=True,
                        max_tokens=8192
                    )
                else:
                    response = caller(
                        system_prompt,
                        prompt
                    )

                entry["response"] = response

                rows, problems = validate_response(
                    response["text"]
                )

                entry["validation"] = problems

                comparison, metrics = calculate_metrics(
                    rows, problems
                )

                comparison["model"] = model
                comparison["condition"] = condition

                comparison_tables.append(comparison)

                metrics["model"] = model
                metrics["condition"] = condition
                metrics["source"] = response["source"]

                metric_rows.append(metrics)

                for key, value in metrics.items():
                    print(f"{key}: {value}")

                print("Missing:", problems["missing"])
                print("Invented:", problems["invented"])

            except Exception as e:

                entry["error"] = str(e)

                metric_rows.append({
                    "model": model,
                    "condition": condition,
                    "error": str(e),
                    "schema_passed": False
                })

                print("Experiment failed:", str(e))

            raw_answers.append(entry)

            # Save progress after every experiment
            (OUTPUT / "t3_llm_answers.json").write_text(
                json.dumps(
                    raw_answers,
                    indent=2,
                    ensure_ascii=False
                ),
                encoding="utf-8"
            )

    if comparison_tables:
        pd.concat(
            comparison_tables,
            ignore_index=True
        ).to_csv(
            OUTPUT / "t3_comparison.csv",
            index=False
        )

    metrics_df = pd.DataFrame(metric_rows)

    report = (
        "SafeStay Chicago - Task 3 LLM Comparison\n\n"
        "Ratings describe relative reported incident volume, "
        "not personal safety.\n"
        "Correlation and percentage errors use matched valid "
        "neighborhoods only.\n"
        "Top-five overlap uses estimated incident counts.\n\n"
        + metrics_df.round(4).to_string(index=False)
    )

    (OUTPUT / "t3_metrics.txt").write_text(
        report,
        encoding="utf-8"
    )

    print("\n--- FINAL COMPARISON ---")
    print(metrics_df.round(4).to_string(index=False))

    print("\nExperiment outputs saved.")


if __name__ == "__main__":
    run_experiment()