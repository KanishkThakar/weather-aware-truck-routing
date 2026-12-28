"""Place search: addresses and towns from Photon (OpenStreetMap), towns from Open-Meteo if it is down."""

import logging

import requests
from django.core.cache import cache

from .errors import PlannerError

log = logging.getLogger(__name__)

PHOTON_URL = "https://photon.komoot.io/api/"
OPEN_METEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
HEADERS = {"User-Agent": "weather-aware-truck-routing-demo"}


def _get(url, params):
    reply = requests.get(url, params=params, headers=HEADERS, timeout=6)
    reply.raise_for_status()
    return reply.json()


def _place(parts, lat, lon):
    label = ", ".join(dict.fromkeys(filter(None, parts)))
    return {"label": label, "lat": round(lat, 5), "lon": round(lon, 5)}


def _photon(text, limit):
    # The centre of the United States, so nearby matches come first. Other countries still work.
    near = {"lat": 39.5, "lon": -98.35, "zoom": 4}
    for f in _get(PHOTON_URL, {"q": text, "limit": limit, "lang": "en", **near})["features"]:
        p, (lon, lat) = f["properties"], f["geometry"]["coordinates"]
        street = " ".join(filter(None, [p.get("housenumber"), p.get("street")]))
        yield _place([p.get("name") or street, p.get("city"), p.get("state"), p.get("countrycode")], lat, lon)


def _open_meteo(text, limit):
    town = text.split(",")[0]
    for p in _get(OPEN_METEO_URL, {"name": town, "count": limit}).get("results", []):
        yield _place([p["name"], p.get("admin1"), p.get("country_code")], p["latitude"], p["longitude"])


def search(text, limit=6):
    key = "geo:" + text.lower().encode().hex()[:200]
    if (hit := cache.get(key)) is not None:
        return hit
    for source in (_photon, _open_meteo):
        try:
            places = {}
            for place in source(text, limit):
                places.setdefault(place["label"], place)
        except (requests.RequestException, ValueError, LookupError) as e:
            log.warning("%s failed: %s", source.__name__, e)
            continue
        result = list(places.values())
        cache.set(key, result, 24 * 3600)
        return result
    raise PlannerError("Place search is not available right now.", 502)
