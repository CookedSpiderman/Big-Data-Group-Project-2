import json
import csv
from pathlib import Path
from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.window import Window

spark = SparkSession.builder \
    .master("local[2]") \
    .appName("SafeStayMonthlyAggregation") \
    .config("spark.sql.shuffle.partitions", "8") \
    .getOrCreate()

spark.sparkContext.setLogLevel("ERROR")

df = spark.read.parquet(
    "data/raw/chicago_classified.parquet"
).cache()

original_count = df.count()

keys = ["community_area", "year", "month"]

# Calculate monthly incident counts
monthly = df.groupBy(*keys).agg(
    F.count("*").alias("total_incidents"),

    F.sum(F.when(
        F.col("category") == "crimes against persons", 1
    ).otherwise(0)).alias("persons_incidents"),

    F.sum(F.when(
        F.col("category") == "crimes against property", 1
    ).otherwise(0)).alias("property_incidents"),

    F.sum(F.when(
        F.col("category") == "other", 1
    ).otherwise(0)).alias("other_incidents")
)

# Count individual offense types
offense_counts = df.groupBy(
    *keys, "primary_type"
).count()

# Rank offenses within each area, year and month
ranking = Window.partitionBy(*keys).orderBy(
    F.desc("count"),
    F.asc("primary_type")
)

ranked = offense_counts.withColumn(
    "offense_rank",
    F.row_number().over(ranking)
)

# Retain the three most common offenses
top_three = ranked.filter(
    F.col("offense_rank") <= 3
)

top_three = top_three.withColumn(
    "label",
    F.concat(
        F.col("primary_type"),
        F.lit(" ("),
        F.col("count").cast("string"),
        F.lit(")")
    )
)

top_three = top_three.groupBy(*keys).agg(
    F.sort_array(
        F.collect_list(
            F.struct("offense_rank", "label")
        )
    ).alias("ranked_offenses")
)

top_three = top_three.withColumn(
    "top_3_offense_types",
    F.concat_ws(
        "; ",
        F.transform(
            "ranked_offenses",
            lambda x: x["label"]
        )
    )
).drop("ranked_offenses")

# Load official neighborhood names
areas = spark.read.option(
    "header", True
).csv("data/provided/community_areas.csv")

areas = areas.withColumn(
    "community_area",
    F.col("community_area").cast("int")
)

if areas.count() != 77 or \
        areas.select("community_area").distinct().count() != 77:
    raise RuntimeError("Invalid community area lookup")

# Create every possible area-year-month combination
years = spark.createDataFrame(
    [(2022,), (2023,), (2024,)],
    ["year"]
)

months = spark.createDataFrame(
    [(m,) for m in range(1, 13)],
    ["month"]
)

calendar = areas.crossJoin(years).crossJoin(months)

# Combine all results
result = calendar.join(
    monthly, keys, "left"
).join(
    top_three, keys, "left"
)

count_columns = [
    "total_incidents",
    "persons_incidents",
    "property_incidents",
    "other_incidents"
]

# Months with no incidents receive zero counts
result = result.fillna(0, subset=count_columns)

result = result.fillna(
    "", subset=["top_3_offense_types"]
)

result = result.select(
    "community_area",
    "neighbourhood",
    "year",
    "month",
    "total_incidents",
    "persons_incidents",
    "property_incidents",
    "other_incidents",
    "top_3_offense_types"
).orderBy(*keys).cache()

# Verify aggregation
row_count = result.count()

aggregated_total = result.agg(
    F.sum("total_incidents")
).first()[0]

invalid_rows = result.filter(
    F.col("total_incidents") != (
        F.col("persons_incidents") +
        F.col("property_incidents") +
        F.col("other_incidents")
    )
).count()

zero_months = result.filter(
    F.col("total_incidents") == 0
).count()

print("\n--- Monthly Aggregation ---")
print("Original classified records:", original_count)
print("Aggregated rows:", row_count)
print("Expected rows:", 77 * 3 * 12)
print("Sum of aggregated incidents:", aggregated_total)
print("Invalid category totals:", invalid_rows)
print("Zero-incident area-months:", zero_months)

if row_count != 2772:
    raise RuntimeError("Unexpected number of summary rows")

if aggregated_total != original_count:
    raise RuntimeError("Incident count mismatch")

if invalid_rows != 0:
    raise RuntimeError("Category count mismatch")

print("Aggregation verification: PASSED")

result.show(10, truncate=False)

# Save required Parquet output
result.write.mode("overwrite").parquet(
    "outputs/neighbourhood_month.parquet"
)

saved = spark.read.parquet(
    "outputs/neighbourhood_month.parquet"
)

if saved.count() != row_count or saved.agg(
    F.sum("total_incidents")
).first()[0] != original_count:
    raise RuntimeError("Saved Parquet verification failed")

# Save convenient CSV version for teammate
with open("outputs/neighbourhood_month.csv", "w",
          newline="", encoding="utf-8") as f:

    writer = csv.writer(f)
    writer.writerow(result.columns)

    for row in result.collect():
        writer.writerow(list(row))

# Load previous cleaning statistics
cleaning = json.loads(
    Path("outputs/t1_cleaning_counts.json").read_text()
)

mapping = json.loads(
    Path("outputs/t1_category_mapping.json").read_text()
)

date_range = df.agg(
    F.min("date").alias("earliest"),
    F.max("date").alias("latest")
).first()

categories = df.groupBy("category").count().collect()

# Generate required Task 1 summary
lines = [
    "SafeStay Chicago - Task 1 Summary",
    "Group 55",
    "",
    "Original records: " + str(cleaning["original_count"]),
    ""
]

lines.append("Cleaning operations:")

for step in cleaning["steps"]:
    lines.append(
        f"{step['step']}: "
        f"before={step['before']}, "
        f"removed={step['removed']}, "
        f"remaining={step['remaining']}"
    )

lines.extend([
    "",
    f"Final cleaned records: {original_count}",
    f"Total removed: {cleaning['original_count'] - original_count}",
    f"Community areas: 77",
    f"Earliest incident: {date_range['earliest']}",
    f"Latest incident: {date_range['latest']}",
    f"Community area mismatches retained: "
    f"{cleaning['community_area_mismatches']}",
    f"Boundary retrieval time: {cleaning['boundary_retrieved_at']}",
    "",
    "Category totals:"
])

for row in categories:
    lines.append(f"{row['category']}: {row['count']}")

lines.append("\nOffense classification mapping:")

for category, offenses in mapping.items():
    lines.append(category + ": " + ", ".join(offenses))

lines.extend([
    "",
    f"Monthly summary rows: {row_count}",
    f"Aggregated incident total: {aggregated_total}",
    f"Zero-incident area-months: {zero_months}",
    "Aggregation verification: PASSED"
])

Path("outputs/t1_summary.txt").write_text(
    "\n".join(lines), encoding="utf-8"
)

print("\n--- Task 1 Outputs ---")
print("neighbourhood_month.parquet saved")
print("neighbourhood_month.csv saved")
print("t1_summary.txt saved")

spark.stop()