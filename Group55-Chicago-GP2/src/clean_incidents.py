import json
from pathlib import Path
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

spark = SparkSession.builder \
    .master("local[2]") \
    .appName("SafeStayDataCleaning") \
    .config("spark.sql.shuffle.partitions", "8") \
    .getOrCreate()

spark.sparkContext.setLogLevel("ERROR")

df = spark.read.parquet("data/raw/chicago_incidents.parquet")

df = df.cache()
original_count = df.count()
previous_count = original_count
cleaning_log = []

print("\n--- Data Cleaning ---")
print(f"Original records: {original_count:,}")

def record_step(name, new_df):
    global df, previous_count

    new_df = new_df.cache()
    current_count = new_df.count()
    removed = previous_count - current_count

    cleaning_log.append({
        "step": name,
        "before": previous_count,
        "removed": removed,
        "remaining": current_count
    })

    print(f"{name}:")
    print(f"  Removed: {removed:,}")
    print(f"  Remaining: {current_count:,}")

    df.unpersist()
    df = new_df
    previous_count = current_count

# Step 1: Remove missing incident IDs
record_step(
    "Missing incident IDs",
    df.filter(
        F.col("id").isNotNull() &
        (F.trim(F.col("id")) != "")
    )
)

# Step 2: Remove duplicate reports
record_step(
    "Duplicate incident IDs",
    df.dropDuplicates(["id"])
)

# Step 3: Convert data types
df = df.withColumn(
    "date", F.try_to_timestamp("date")
).withColumn(
    "community_area", F.col("community_area").cast("int")
).withColumn(
    "latitude", F.col("latitude").cast("double")
).withColumn(
    "longitude", F.col("longitude").cast("double")
)

# Step 4: Remove missing or invalid dates
record_step(
    "Missing or invalid dates",
    df.filter(F.col("date").isNotNull())
)

# Step 5: Verify date range
record_step(
    "Dates outside 2022-2024",
    df.filter(F.year("date").between(2022, 2024))
)

# Step 6: Validate community area
record_step(
    "Invalid community areas",
    df.filter(
        F.col("community_area").isNotNull() &
        F.col("community_area").between(1, 77)
    )
)

# Step 7: Validate geographic coordinates
record_step(
    "Missing or invalid coordinates",
    df.filter(
        F.col("latitude").isNotNull() &
        F.col("longitude").isNotNull() &
        F.col("latitude").between(-90, 90) &
        F.col("longitude").between(-180, 180)
    )
)

# Step 8: Extract year and month
df = df.withColumn("year", F.year("date")) \
       .withColumn("month", F.month("date"))

print("\n--- Preliminary Cleaning Summary ---")

final_count = df.count()

print(f"Original records: {original_count:,}")
print(f"Remaining records: {final_count:,}")
print(f"Total removed: {original_count - final_count:,}")

print("Unique community areas:",
      df.select("community_area").distinct().count())

df.agg(
    F.min("date").alias("earliest_date"),
    F.max("date").alias("latest_date")
).show(truncate=False)

print("\n--- Updated Schema ---")
df.printSchema()

# Save intermediate cleaned dataset
df.write.mode("overwrite").parquet(
    "data/raw/chicago_precleaned.parquet"
)

# Save cleaning statistics for the final Task 1 summary
Path("outputs/t1_cleaning_counts.json").write_text(
    json.dumps({
        "original_count": original_count,
        "remaining_count": final_count,
        "steps": cleaning_log
    }, indent=2)
)

print("Preliminary cleaned dataset saved.")
print("Cleaning statistics saved.")

spark.stop()