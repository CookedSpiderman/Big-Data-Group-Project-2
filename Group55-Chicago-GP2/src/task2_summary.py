import calendar
from pathlib import Path
from task2_outlook import get_monthly_outlook, get_ranked_lists
from llm_utils import grounded_summary, validate_numbers

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "outputs"


def generate_month_summary(month):

    month_name = calendar.month_name[month]

    outlook = get_monthly_outlook(month)
    ranked = get_ranked_lists(outlook)

    columns = [
        "list_type",
        "rank",
        "neighbourhood",
        "avg_incidents",
        "avg_persons",
        "avg_property",
        "avg_other",
        "city_share_pct",
        "seasonal_ratio"
    ]

    source_data = ranked[columns].round(4).to_csv(
    	index=False
    )

    question = (
    f"Explain Chicago's historical reported incident "
    f"patterns for {month_name}.\n\n"

    "Definitions:\n"
    "- avg_incidents is the selected month's historical average.\n"
    "- seasonal_ratio compares a neighborhood's selected "
    "month against its OWN usual monthly average, not the "
    "city average.\n"
    "- A seasonal ratio above one means more incidents "
    "than usual for that neighborhood.\n"
    "- city_share_pct is the neighborhood's percentage "
    "of the city's reported incidents.\n\n"

    "Strict requirements:\n"
    "- Write three short paragraphs, one for each ranked list.\n"
    "- Discuss the leading neighborhood in each list.\n"
    "- Include its average incident count.\n"
    "- Include the seasonal ratio for the largest "
    "seasonal increase.\n"
    "- Copy numerical values exactly from the CSV.\n"
    "- Do not calculate percentage increases from ratios.\n"
    "- Do not round or calculate additional statistics.\n"
    "- Do not compare seasonal ratios to the city average.\n"
    "- Do not describe neighborhoods as safe or dangerous.\n"
    "- Explain that historical reported incidents do not "
    "directly measure personal safety.\n"
    )

    result = grounded_summary(
        source_data,
        question
    )

    print(f"\n--- {month_name.upper()} LLM SUMMARY ---")
    print("Source:", result["source"])
    print("Number check:", result["passed"])
    print("Unsupported numbers:",
          result["unsupported_numbers"])

    if result["passed"]:
        summary = result["text"]
        print("\n" + summary)

    else:
        summary = (
            "LLM explanation unavailable or failed validation. "
            "Displaying the underlying statistics instead.\n\n"
            "```csv\n" + source_data + "\n```"
        )

        print(summary)

    output_path = (
        OUTPUT_DIR /
        f"t2_summary_{month_name.lower()}.md"
    )

    report = (
        f"# Chicago Monthly Outlook: {month_name}\n\n"
        f"Data source: Chicago reported incidents, 2022-2024\n\n"
        f"LLM source: {result['source']}\n\n"
        f"Number validation passed: {result['passed']}\n\n"
        f"{summary}\n"
    )

    output_path.write_text(report, encoding="utf-8")

    print("Saved:", output_path.name)

    return result


if __name__ == "__main__":

    print("--- Numerical Validation Tests ---")

    test_data = "Austin: 1124.67, Edison Park: 23.33"

    valid = validate_numbers(
        "Austin averaged 1124.67 incidents.",
        test_data
    )

    invalid = validate_numbers(
        "Austin averaged 1500 incidents.",
        test_data
    )

    print("Valid response test:", valid)
    print("Invalid response test:", invalid)

    assert valid["passed"]
    assert not invalid["passed"]

    print("Validation unit tests: PASSED")

    for month in [7, 12]:
        generate_month_summary(month)