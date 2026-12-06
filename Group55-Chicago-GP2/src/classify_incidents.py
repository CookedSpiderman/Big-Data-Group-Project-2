from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pathlib import Path
import json

spark = SparkSession.builder \
    .master("local[2]") \
    .appName("SafeStayIncidentClassification") \
    .getOrCreate()

spark.sparkContext.setLogLevel("ERROR")

df = spark.read.parquet(
    "data/raw/chicago_cleaned.parquet"
)

persons = [
    "BATTERY",
    "ASSAULT",
    "HOMICIDE",
    "CRIMINAL SEXUAL ASSAULT",
    "SEX OFFENSE",
    "OFFENSE INVOLVING CHILDREN",
    "STALKING",
    "INTIMIDATION",
    "KIDNAPPING",
    "HUMAN TRAFFICKING"
]

property_crimes = [
    "THEFT",
    "CRIMINAL DAMAGE",
    "MOTOR VEHICLE THEFT",
    "DECEPTIVE PRACTICE",
    "ROBBERY",
    "BURGLARY",
    "ARSON"
]

other = [
    "OTHER OFFENSE",
    "WEAPONS VIOLATION",
    "NARCOTICS",
    "CRIMINAL TRESPASS",
    "PUBLIC PEACE VIOLATION",
    "INTERFERENCE WITH PUBLIC OFFICER",
    "PROSTITUTION",
    "LIQUOR LAW VIOLATION",
    "CONCEALED CARRY LICENSE VIOLATION",
    "OBSCENITY",
    "GAMBLING",
    "PUBLIC INDECENCY",
    "OTHER NARCOTIC VIOLATION",
    "NON-CRIMINAL"
]

# Verify that all offense types are accounted for
actual_types = {
    row["primary_type"]
    for row in df.select("primary_type").distinct().collect()
}

known_types = set(persons + property_crimes + other)

unknown_types = actual_types - known_types

if unknown_types:
    raise ValueError(f"Unmapped offense types: {unknown_types}")

# Create the category column
df = df.withColumn(
    "category",
    F.when(
        F.col("primary_type").isin(persons),
        "crimes against persons"
    ).when(
        F.col("primary_type").isin(property_crimes),
        "crimes against property"
    ).otherwise("other")
).cache()

total = df.count()

print("\n--- Incident Classification ---")
print("Total records:", total)
print("Unique offense types:", len(actual_types))
print("Unmapped offense types:", len(unknown_types))

# Calculate category totals and percentages
summary = df.groupBy("category").count()

summary = summary.withColumn(
    "percentage",
    F.round(F.col("count") / total * 100, 2)
)

summary.orderBy(F.desc("count")).show(truncate=False)

# Verify classification preserved all records
classified_total = summary.agg(
    F.sum("count")
).first()[0]

if classified_total != total:
    raise RuntimeError("Classification count mismatch")

print("Classification verification: PASSED")

# Save classified dataset
df.write.mode("overwrite").parquet(
    "data/raw/chicago_classified.parquet"
)

# Save the exact category mapping for documentation
mapping = {
    "crimes against persons": persons,
    "crimes against property": property_crimes,
    "other": other
}

Path("outputs/t1_category_mapping.json").write_text(
    json.dumps(mapping, indent=2)
)

print("Classified dataset saved.")
print("Category mapping saved.")

spark.stop()