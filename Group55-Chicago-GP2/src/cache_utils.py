import json
import time
import hashlib
import requests
from pathlib import Path
from datetime import datetime, timezone

CACHE_DIR = Path("cache")

def cached_request(url, params=None, headers=None, method="GET",
                   json_body=None, form_data=None, refresh=False,
                   cache_group="general"):

    folder = CACHE_DIR / cache_group
    folder.mkdir(parents=True, exist_ok=True)

    request_info = {
        "method": method.upper(),
        "url": url,
        "params": params,
        "json_body": json_body,
        "form_data": form_data
    }

    cache_key = hashlib.sha256(
        json.dumps(request_info, sort_keys=True).encode()
    ).hexdigest()

    cache_file = folder / f"{cache_key}.json"

    if cache_file.exists() and not refresh:
        saved = json.loads(cache_file.read_text())
        saved["source"] = "Cache"
        return saved

    time.sleep(1.1)

    try:
        response = requests.request(
            method=method,
            url=url,
            params=params,
            headers=headers,
            json=json_body,
            data=form_data,
            timeout=90
        )

        response.raise_for_status()

        result = {
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "data": response.json()
        }

        cache_file.write_text(json.dumps(result, indent=2))
        result["source"] = "Live API"

        return result

    except (requests.RequestException, ValueError):
        if cache_file.exists():
            saved = json.loads(cache_file.read_text())
            saved["source"] = "Cache (API unavailable)"
            return saved

        raise