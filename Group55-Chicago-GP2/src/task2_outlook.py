import pandas as pd
import calendar
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "outputs/neighbourhood_month.csv"
OUTPUT_DIR = ROOT / "outputs"

def get_monthly_outlook(month):

    if not isinstance(month, int) or not 1 <= month <= 12:
        raise ValueError("Month must be an integer from 1 to 12")

    df = pd.read_csv(DATA_PATH)

    keys = ["community_area", "neighbourhood"]

    # Average incidents across all 36 months
    baseline = df.groupby(keys)["total_incidents"] \
        .mean().reset_index()

    baseline = baseline.rename(columns={
        "total_incidents": "baseline_monthly_avg"
    })

    # Select the requested month
    selected = df[df["month"] == month]

    # Average the selected month across three years
    outlook = selected.groupby(keys).agg(
        avg_incidents=("total_incidents", "mean"),
        avg_persons=("persons_incidents", "mean"),
        avg_property=("property_incidents", "mean"),
        avg_other=("other_incidents", "mean")
    ).reset_index()

    # Combine selected month and baseline statistics
    outlook = outlook.merge(baseline, on=keys)

    city_avg = outlook["avg_incidents"].sum()

    # Percentage of city incidents
    outlook["city_share_pct"] = (
        outlook["avg_incidents"] / city_avg * 100
    )

    # Seasonal ratio
    outlook["seasonal_ratio"] = (
        outlook["avg_incidents"] /
        outlook["baseline_monthly_avg"]
    )

    outlook["month"] = month

    # Verify all community areas are included
    if len(outlook) != 77:
        raise RuntimeError("Missing community areas")

    if abs(outlook["city_share_pct"].sum() - 100) > 0.001:
        raise RuntimeError("City share verification failed")

    return outlook.sort_values(
        ["avg_incidents", "community_area"],
        ascending=[False, True]
    ).reset_index(drop=True)


def get_ranked_lists(outlook):

    most = outlook.sort_values(
        ["avg_incidents", "community_area"],
        ascending=[False, True]
    ).head(5).copy()

    seasonal = outlook.sort_values(
        ["seasonal_ratio", "community_area"],
        ascending=[False, True]
    ).head(5).copy()

    fewest = outlook.sort_values(
        ["avg_incidents", "community_area"],
        ascending=[True, True]
    ).head(5).copy()

    most["list_type"] = "Most reported incidents"
    seasonal["list_type"] = "Largest seasonal increase"
    fewest["list_type"] = "Fewest reported incidents"

    for table in [most, seasonal, fewest]:
        table["rank"] = range(1, 6)

    ranked = pd.concat(
        [most, seasonal, fewest],
        ignore_index=True
    )

    columns = [
        "month",
        "list_type",
        "rank",
        "community_area",
        "neighbourhood",
        "avg_incidents",
        "avg_persons",
        "avg_property",
        "avg_other",
        "baseline_monthly_avg",
        "city_share_pct",
        "seasonal_ratio"
    ]

    return ranked[columns]


def save_outlook(month):

    month_name = calendar.month_name[month].lower()

    outlook = get_monthly_outlook(month)
    ranked = get_ranked_lists(outlook)

    city_avg = outlook["avg_incidents"].sum()

    # Round only after completing the rankings
    outlook = outlook.round(4)
    ranked = ranked.round(4)

    # Required Task 2 ranked output
    ranked.to_csv(
        OUTPUT_DIR / f"t2_outlook_{month_name}.csv",
        index=False
    )

    # Additional full table for Tasks 4, 5 and 8
    outlook.to_csv(
        OUTPUT_DIR / f"t2_all_areas_{month_name}.csv",
        index=False
    )

    print(f"\n--- {month_name.upper()} OUTLOOK ---")
    print("Community areas:", len(outlook))
    print("Ranked rows:", len(ranked))
    print("Average city incidents:", round(city_avg, 2))

    display_columns = [
        "rank",
        "neighbourhood",
        "avg_incidents",
        "avg_persons",
        "avg_property",
        "city_share_pct",
        "seasonal_ratio"
    ]

    for name, table in ranked.groupby(
        "list_type", sort=False
    ):
        print(f"\n{name}:")
        print(
            table[display_columns]
            .round(2)
            .to_string(index=False)
        )

    print("\nOutlook verification: PASSED")
    print(f"Saved t2_outlook_{month_name}.csv")
    print(f"Saved t2_all_areas_{month_name}.csv")


if __name__ == "__main__":

    for month in [7, 12]:
        save_outlook(month)