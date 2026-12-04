import os
import json
import requests
from pathlib import Path
from datetime import datetime, timezone

url = "https://data.cityofchicago.org/resource/ijzp-q8t2.json"

headers = {
    "X-App-Token": os.environ["SOCRATA_APP_TOKEN"]
}

params = {
    "$limit": 5,
    "$where": "date >= '2022-01-01T00:00:00' AND date < '2025-01-01T00:00:00'",
    "$order": "id",
    "$select": "id,date,primary_type,iucr,community_area,latitude,longitude"
}

cache_path = Path("cache/api_test.json")

if cache_path.exists():
    cached = json.loads(cache_path.read_text())
    incidents = cached["data"]
    print("Source: Cache")
else:
    response = requests.get(url, headers=headers, params=params, timeout=60)
    response.raise_for_status()
    incidents = response.json()

    cached = {
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "data": incidents
    }

    cache_path.write_text(json.dumps(cached, indent=2))
    print("Source: Live API")

print("Records retrieved:", len(incidents))
print(json.dumps(incidents, indent=2))