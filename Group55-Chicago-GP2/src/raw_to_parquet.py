from pyspark.sql import SparkSession
from pyspark.sql.types import StructType, StructField, StringType

spark = SparkSession.builder \
    .master("local[2]") \
    .appName("SafeStayRawIngestion") \
    .getOrCreate()

spark.sparkContext.setLogLevel("ERROR")

schema = StructType([
    StructField("id", StringType(), True),
    StructField("date", StringType(), True),
    StructField("primary_type", StringType(), True),
    StructField("iucr", StringType(), True),
    StructField("community_area", StringType(), True),
    StructField("latitude", StringType(), True),
    StructField("longitude", StringType(), True)
])

raw_path = "data/raw/chicago_incidents.jsonl"
parquet_path = "data/raw/chicago_incidents.parquet"

df = spark.read \
    .schema(schema) \
    .option("mode", "FAILFAST") \
    .json(raw_path)

raw_count = df.count()

print("\n--- Raw Incident Data ---")
print("Total records:", raw_count)

df.printSchema()
df.show(5, truncate=False)

df.write \
    .mode("overwrite") \
    .parquet(parquet_path)

parquet_df = spark.read.parquet(parquet_path)
parquet_count = parquet_df.count()

print("\n--- Parquet Verification ---")
print("Original record count:", raw_count)
print("Parquet record count:", parquet_count)

if raw_count != parquet_count:
    raise RuntimeError("Record count mismatch.")

print("Count verification: PASSED")
print("Saved to:", parquet_path)

spark.stop()