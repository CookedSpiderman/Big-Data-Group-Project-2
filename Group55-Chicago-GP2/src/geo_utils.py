"""
Shared geographic helpers for Tasks 4, 5 and 8.

- find_community_area(lat, lon): which Chicago community area contains a
  point, using our own ray-casting point-in-polygon test.
- haversine_km(lat1, lon1, lat2, lon2): great-circle distance in km.

Boundaries come from Chicago's community area dataset (igwz-8jzy), already
downloaded by validate_locations.py to data/provided/community_areas.geojson.

Note: GeoJSON stores coordinates as [longitude, latitude] (x, y).
Every public function here takes (lat, lon) and swaps internally.
"""

import json
import math
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOUNDARY_PATH = ROOT / "data" / "provided" / "community_areas.geojson"

EARTH_RADIUS_KM = 6371.0088  # mean Earth radius


# ---------------------------------------------------------------------------
# Loading boundaries
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def load_community_areas():
    """
    Returns (areas, names):
      areas[area_id] = list of (bbox, polygon) pairs
          bbox    = (min_lon, min_lat, max_lon, max_lat)
          polygon = [outer_ring, hole_ring, ...], each ring a list of [lon, lat]
      names[area_id] = "Rogers Park", ...
    Loaded once per process (lru_cache), so repeated lookups are fast.
    """
    geojson = json.loads(BOUNDARY_PATH.read_text(encoding="utf-8"))

    areas, names = {}, {}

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
            raise ValueError(f"Unsupported geometry: {geometry['type']}")

        for polygon in polygons:
            outer = polygon[0]
            lons = [p[0] for p in outer]
            lats = [p[1] for p in outer]
            bbox = (min(lons), min(lats), max(lons), max(lats))
            areas.setdefault(area_id, []).append((bbox, polygon))

    if set(areas) != set(range(1, 78)):
        raise RuntimeError("Expected community areas 1-77 in boundary file")

    return areas, names


def community_area_name(area_id):
    _, names = load_community_areas()
    return names.get(area_id)


# ---------------------------------------------------------------------------
# Ray casting
# ---------------------------------------------------------------------------

def point_in_ring(x, y, ring):
    """
    Ray casting: cast a horizontal ray from (x, y) toward +x and count how
    many ring edges it crosses. Odd = inside, even = outside.

    x = longitude, y = latitude, ring = list of [lon, lat] vertices.
    """
    inside = False
    n = len(ring)

    for i in range(n):
        x1, y1 = ring[i - 1][0], ring[i - 1][1]   # previous vertex (wraps to last)
        x2, y2 = ring[i][0], ring[i][1]           # current vertex

        # Only edges that straddle the ray's height can be crossed.
        # Using > on one side and <= on the other (via !=) means a vertex
        # sitting exactly at height y is counted once, not twice.
        if (y1 > y) != (y2 > y):
            # x-coordinate where this edge crosses the line at height y
            x_cross = x1 + (y - y1) * (x2 - x1) / (y2 - y1)

            # The ray goes right, so only crossings to the right count
            if x < x_cross:
                inside = not inside

    return inside


def point_in_polygon(x, y, polygon):
    """Inside the outer ring and not inside any hole."""
    if not point_in_ring(x, y, polygon[0]):
        return False
    return not any(point_in_ring(x, y, hole) for hole in polygon[1:])


def find_community_area(lat, lon):
    """
    Returns the community area number (int 1-77) that contains the point,
    or None if the point is outside Chicago.
    """
    if lat is None or lon is None:
        return None

    x, y = float(lon), float(lat)
    areas, _ = load_community_areas()

    for area_id, parts in areas.items():
        for bbox, polygon in parts:
            min_x, min_y, max_x, max_y = bbox
            # Cheap rectangle check first; skips most polygons instantly
            if not (min_x <= x <= max_x and min_y <= y <= max_y):
                continue
            if point_in_polygon(x, y, polygon):
                return area_id

    return None


# ---------------------------------------------------------------------------
# Haversine
# ---------------------------------------------------------------------------

def haversine_km(lat1, lon1, lat2, lon2):
    """
    Great-circle distance between two (lat, lon) points in kilometres.

    a = sin^2(dlat/2) + cos(lat1) * cos(lat2) * sin^2(dlon/2)
    d = 2R * asin(sqrt(a))
    """
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)

    a = (math.sin(dphi / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2)

    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


# ---------------------------------------------------------------------------
# Self-test: python src/geo_utils.py
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [
        ("Willis Tower", 41.8789, -87.6359, 32),      # Loop
        ("Navy Pier", 41.8917, -87.6086, 8),          # Near North Side
        ("Wrigley Field", 41.9484, -87.6553, 6),      # Lake View
        ("Museum of Science and Industry", 41.7906, -87.5831, 41),  # Hyde Park
        ("Dallas, TX (outside)", 32.7767, -96.7970, None),
    ]

    passed = 0
    for name, lat, lon, expected in tests:
        got = find_community_area(lat, lon)
        label = community_area_name(got) if got else "outside Chicago"
        ok = got == expected
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {got} ({label})")

    d = haversine_km(41.8789, -87.6359, 41.8917, -87.6086)
    print(f"\nWillis Tower -> Navy Pier: {d:.2f} km")
    print(f"\n{passed}/{len(tests)} area lookups passed")
