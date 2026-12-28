"""Place search, using Photon (OpenStreetMap data)."""

import requests
from django.core.cache import cache

from .errors import PlannerError

URL = "https://photon.komoot.io/api/"


def search(text, limit=6):
    key = "geo:" + text.lower().encode().hex()[:200]
    if (hit := cache.get(key)) is not None:
        return hit
    params = {"q": text, "limit": limit, "lang": "en", "lat": 39.5, "lon": -98.35, "zoom": 4}
    headers = {"User-Agent": "weather-aware-truck-routing-demo"}
    try:
        reply = requests.get(URL, params=params, headers=headers, timeout=8)
        reply.raise_for_status()
        features = reply.json()["features"]
    except (requests.RequestException, ValueError, KeyError) as e:
        raise PlannerError("Place search is not available right now.", 502) from e
    places = {}
    for f in features:
        p, (lon, lat) = f["properties"], f["geometry"]["coordinates"]
        street = " ".join(filter(None, [p.get("housenumber"), p.get("street")]))
        parts = [p.get("name") or street, p.get("city"), p.get("state"), p.get("countrycode")]
        label = ", ".join(dict.fromkeys(filter(None, parts)))
        places.setdefault(label, {"label": label, "lat": round(lat, 5), "lon": round(lon, 5)})
    result = list(places.values())
    cache.set(key, result, 24 * 3600)
    return result
