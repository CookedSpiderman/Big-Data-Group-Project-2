import pandas as pd
import calendar
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "outputs"


def get_best_months():

    weather = pd.read_csv(
        ROOT / "data/provided/city_temperature.csv",
        low_memory=False
    )

    weather.columns = weather.columns.str.strip()

    required = {
        "City", "Year", "Month",
        "Day", "AvgTemperature"
    }

    if not required.issubset(weather.columns):
        raise ValueError(
            f"Missing columns: {required - set(weather.columns)}"
        )

    # Select Chicago
    weather = weather[
        weather["City"].astype(str).str.strip()
        .str.lower() == "chicago"
    ].copy()

    if "State" in weather.columns:
        weather = weather[
            weather["State"].astype(str).str.strip()
            .str.lower() == "illinois"
        ].copy()

    # Convert numerical columns
    for col in ["Year", "Month", "Day", "AvgTemperature"]:
        weather[col] = pd.to_numeric(
            weather[col], errors="coerce"
        )

    # Select the required historical period
    weather = weather[
        weather["Year"].between(2020, 2024)
    ].copy()

    initial_count = len(weather)

    # Remove missing temperatures and -99 sentinel values
    weather = weather[
        weather["AvgTemperature"].notna() &
        (weather["AvgTemperature"] != -99)
    ].copy()

    # Validate dates
    weather["date"] = pd.to_datetime(
        weather[["Year", "Month", "Day"]],
        errors="coerce"
    )

    weather = weather.dropna(subset=["date"])

    weather = weather.drop_duplicates(
        subset=["date", "AvgTemperature"]
    )

    if weather.empty:
        raise RuntimeError(
            "No valid Chicago temperature records for 2020-2024"
        )

    # Average any repeated measurements for the same day
    daily = weather.groupby("date")[
        "AvgTemperature"
    ].mean().reset_index()

    daily["month"] = daily["date"].dt.month
    daily["year"] = daily["date"].dt.year

    # Calculate average temperature by calendar month
    temperatures = daily.groupby("month").agg(
        avg_temperature_f=("AvgTemperature", "mean"),
        temperature_days=("AvgTemperature", "count"),
        temperature_years=("year", "nunique")
    ).reset_index()

    temperatures["distance_from_70"] = abs(
        temperatures["avg_temperature_f"] - 70
    )

    print("\n--- Temperature Data ---")
    print("Initial records:", initial_count)
    print("Valid daily observations:", len(daily))
    print("Years represented:",
          sorted(daily["year"].unique().tolist()))

    print("Date range:",
          daily["date"].min(),
          "to", daily["date"].max())

    print(temperatures.round(2).to_string(index=False))

    # Load aggregated incident data
    incidents = pd.read_csv(
        OUTPUT / "neighbourhood_month.csv"
    )

    # Sum every community area for each year and month
    city_monthly = incidents.groupby(
        ["year", "month"]
    )["total_incidents"].sum().reset_index()

    # Average each calendar month across three years
    city_average = city_monthly.groupby("month")[
        "total_incidents"
    ].mean().reset_index()

    city_average = city_average.rename(columns={
        "total_incidents": "avg_city_incidents"
    })

    # Combine temperature and incident statistics
    result = temperatures.merge(
        city_average, on="month"
    )

    if len(result) != 12:
        raise RuntimeError(
            "Not all twelve months have data"
        )

    # Rank both factors: lower is better
    result["temperature_rank"] = result[
        "distance_from_70"
    ].rank(method="average", ascending=True)

    result["incident_rank"] = result[
        "avg_city_incidents"
    ].rank(method="average", ascending=True)

    # Equal weighting
    result["combined_score"] = (
        result["temperature_rank"] +
        result["incident_rank"]
    ) / 2

    result = result.sort_values(
        ["combined_score", "distance_from_70",
         "avg_city_incidents", "month"]
    ).reset_index(drop=True)

    result["overall_rank"] = range(1, 13)

    result["month_name"] = result["month"].apply(
        lambda m: calendar.month_name[int(m)]
    )

    result["recommended"] = result["overall_rank"] <= 3

    columns = [
        "overall_rank",
        "month",
        "month_name",
        "avg_temperature_f",
        "distance_from_70",
        "avg_city_incidents",
        "temperature_rank",
        "incident_rank",
        "combined_score",
        "temperature_days",
        "temperature_years",
        "recommended"
    ]

    return result[columns]


if __name__ == "__main__":

    result = get_best_months()

    print("\n--- Best Months to Visit ---")
    print(result.round(2).to_string(index=False))

    print("\n--- Top Three Recommendations ---")

    for _, row in result.head(3).iterrows():

        print(
            f"{row['overall_rank']}. "
            f"{row['month_name']} | "
            f"Temperature: {row['avg_temperature_f']:.2f} F | "
            f"Average reported incidents: "
            f"{row['avg_city_incidents']:.2f} | "
            f"Score: {row['combined_score']:.2f}"
        )

    result.round(4).to_csv(
        OUTPUT / "t6_best_months.csv",
        index=False
    )

    print("\nSaved: t6_best_months.csv")