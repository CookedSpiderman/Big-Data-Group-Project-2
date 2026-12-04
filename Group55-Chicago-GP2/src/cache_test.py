import os
from cache_utils import cached_request

url = "https://data.cityofchicago.org/resource/ijzp-q8t2.json"

headers = {
    "X-App-Token": os.environ["SOCRATA_APP_TOKEN"]
}

params = {
    "$select": "count(*) AS total",
    "$where": "date >= '2022-01-01T00:00:00' AND date < '2025-01-01T00:00:00'"
}

result = cached_request(
    url,
    params=params,
    headers=headers,
    cache_group="chicago"
)

print("Source:", result["source"])
print("Retrieved at:", result["retrieved_at"])
print("Total incidents:", result["data"][0]["total"])