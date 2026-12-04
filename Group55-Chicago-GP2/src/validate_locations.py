import os
import csv
import json
from pathlib import Path
from cache_utils import cached_request
from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import IntegerType

# Download official Chicago community area boundaries
url = "https://data.cityofchicago.org/resource/igwz-8jzy.geojson"

result = cached_request(
    url,
    params={"$limit": 100},
    headers={"X-App-Token": os.environ["SOCRATA_APP_TOKEN"]},
    cache_group="boundaries"
)

geojson = result["data"]

Path("data/provided/community_areas.geojson").write_text(
    json.dumps(geojson)
)

areas = {}
names = {}

for feature in geojson["features"]:
    props = feature["properties"]
    area_id = int(props["area_numbe"])
    names[area_id] = props["community"].title()

    geometry = feature["geometry"]

    if geometry["type"] == "Polygon":
        polygons = [geometry["coordinates"]]
    elif geometry["type"] == "MultiPolygon":
        polygons = geometry["coordinates"]
    else:
        raise ValueError("Unsupported geometry type")

    areas.setdefault(area_id, [])

    for polygon in polygons:
        outer = polygon[0]

        xs = [p[0] for p in outer]
        ys = [p[1] for p in outer]

        bbox = (min(xs), min(ys), max(xs), max(ys))

        areas[area_id].append((bbox, polygon))

if set(areas) != set(range(1, 78)):
    raise RuntimeError("Incomplete community area boundaries")

print("Boundary source:", result["source"])
print("Retrieved at:", result["retrieved_at"])
print("Community areas loaded:", len(areas))

# Create community area name lookup table
with open("data/provided/community_areas.csv", "w",
          newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["community_area", "neighbourhood"])

    for area_id in sorted(names):
        writer.writerow([area_id, names[area_id]])

# Ray-casting algorithm
def inside_ring(x, y, ring):
    inside = False

    for i in range(len(ring)):
        x1, y1 = ring[i - 1][:2]
        x2, y2 = ring[i][:2]

        # Include points directly on the boundary
        cross = (x - x1)*(y2 - y1) - (y - y1)*(x2 - x1)

        if abs(cross) < 1e-12:
            if (min(x1, x2) <= x <= max(x1, x2)
                    and min(y1, y2) <= y <= max(y1, y2)):
                return True

        if (y1 > y) != (y2 > y):
            intersection = x1 + (y-y1)*(x2-x1)/(y2-y1)

            if x < intersection:
                inside = not inside

    return inside

def inside_area(x, y, polygons):
    for bbox, polygon in polygons:
        xmin, ymin, xmax, ymax = bbox

        if not (xmin <= x <= xmax and ymin <= y <= ymax):
            continue

        if inside_ring(x, y, polygon[0]):
            if not any(inside_ring(x, y, hole)
                       for hole in polygon[1:]):
                return True

    return False

# Start Spark
spark = SparkSession.builder \
    .master("local[2]") \
    .appName("SafeStayGeographicValidation") \
    .getOrCreate()

spark.sparkContext.setLogLevel("ERROR")

broadcast_areas = spark.sparkContext.broadcast(areas)

def find_area(longitude, latitude, reported_area):
    boundaries = broadcast_areas.value

    # Check the reported community area first
    if inside_area(longitude, latitude,
                   boundaries[reported_area]):
        return reported_area

    # If necessary, check the remaining community areas
    for area_id, polygons in boundaries.items():
        if area_id != reported_area:
            if inside_area(longitude, latitude, polygons):
                return area_id

    return None

find_area_udf = F.udf(find_area, IntegerType())

df = spark.read.parquet(
    "data/raw/chicago_precleaned.parquet"
)

df = df.withColumn(
    "coordinate_area",
    find_area_udf("longitude", "latitude", "community_area")
).cache()

stats = df.agg(
    F.count("*").alias("before"),
    F.sum(
        F.when(F.col("coordinate_area").isNull(), 1).otherwise(0)
    ).alias("outside"),
    F.sum(
        F.when(
            F.col("coordinate_area") != F.col("community_area"), 1
        ).otherwise(0)
    ).alias("mismatches")
).first()

cleaned = df.filter(
    F.col("coordinate_area").isNotNull()
).drop("coordinate_area")

final_count = cleaned.count()

print("\n--- Geographic Validation ---")
print("Before validation:", stats["before"])
print("Outside Chicago:", stats["outside"])
print("Community area mismatches:", stats["mismatches"])
print("Remaining records:", final_count)
print("Unique community areas:",
      cleaned.select("community_area").distinct().count())

cleaned.write.mode("overwrite").parquet(
    "data/raw/chicago_cleaned.parquet"
)

# Update cleaning statistics
log_path = Path("outputs/t1_cleaning_counts.json")
log = json.loads(log_path.read_text())

log["steps"] = [
    step for step in log["steps"]
    if step["step"] != "Outside Chicago boundaries"
]

log["steps"].append({
    "step": "Outside Chicago boundaries",
    "before": stats["before"],
    "removed": stats["outside"],
    "remaining": final_count
})

log["remaining_count"] = final_count
log["community_area_mismatches"] = stats["mismatches"]
log["boundary_retrieved_at"] = result["retrieved_at"]

log_path.write_text(json.dumps(log, indent=2))

print("\nFinal cleaned dataset saved.")
print("Community area lookup table saved.")
print("Cleaning statistics updated.")

print("\n--- Unique Offense Types ---")
cleaned.groupBy("primary_type").count() \
    .orderBy(F.desc("count")).show(100, truncate=False)

spark.stop()