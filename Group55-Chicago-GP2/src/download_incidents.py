import os
import json
from pathlib import Path
from cache_utils import cached_request

URL = "https://data.cityofchicago.org/resource/ijzp-q8t2.json"

HEADERS = {
    "X-App-Token": os.environ["SOCRATA_APP_TOKEN"]
}

DATE_FILTER = "date >= '2022-01-01T00:00:00' AND date < '2025-01-01T00:00:00'"

PAGE_SIZE = 10000

raw_dir = Path("data/raw")
raw_dir.mkdir(parents=True, exist_ok=True)

output_file = raw_dir / "chicago_incidents.jsonl"
temp_file = raw_dir / "chicago_incidents.tmp"

count_result = cached_request(
    URL,
    params={
        "$select": "count(*) AS total",
        "$where": DATE_FILTER
    },
    headers=HEADERS,
    cache_group="chicago"
)

expected_total = int(count_result["data"][0]["total"])

offset = 0
total_downloaded = 0
page = 1

print(f"Expected records: {expected_total:,}")

with temp_file.open("w", encoding="utf-8") as f:
    while True:
        params = {
            "$select": "id,date,primary_type,iucr,community_area,latitude,longitude",
            "$where": DATE_FILTER,
            "$order": "id",
            "$limit": PAGE_SIZE,
            "$offset": offset
        }

        result = cached_request(
            URL,
            params=params,
            headers=HEADERS,
            cache_group="chicago_incidents"
        )

        records = result["data"]

        for record in records:
            f.write(json.dumps(record) + "\n")

        total_downloaded += len(records)

        print(
            f"Page {page} | {result['source']} | "
            f"Downloaded: {total_downloaded:,}/{expected_total:,}",
            flush=True
        )

        if len(records) < PAGE_SIZE:
            break

        offset += PAGE_SIZE
        page += 1

print("\n--- Download Summary ---")
print(f"Expected records: {expected_total:,}")
print(f"Downloaded records: {total_downloaded:,}")

if total_downloaded != expected_total:
    raise RuntimeError("Record count mismatch. Investigate before continuing.")

temp_file.replace(output_file)

print("Count verification: PASSED")
print("Saved to:", output_file)