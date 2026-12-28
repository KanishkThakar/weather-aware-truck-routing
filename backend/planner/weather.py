"""Hourly wind, rain and snow from Open-Meteo, in the units of the risk table."""

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import requests
from django.core.cache import cache

from .errors import PlannerError
from .geo import interpolate

log = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"
FORECAST_DAYS = 15
PLACES_PER_REQUEST = 60
CACHE_SECONDS = 20 * 60
HOUR = 3600


@dataclass(frozen=True)
class Reading:
    wind_mph: float
    gust_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass(frozen=True)
class Forecast:
    timezone: str
    times: list  # unix seconds, one an hour
    wind: list
    gust: list
    rain: list
    snow: list

    def at(self, unix):
        """Wind is a value at an instant, so it is interpolated between hours. Rain and snow are
        totals for the hour *ending* at each timestamp, so 14:20 uses the 15:00 value."""
        if not self.times[0] <= unix <= self.times[-1]:
            raise PlannerError("The forecast does not reach that far ahead. Choose an earlier departure.")
        ending = -int(-(unix - self.times[0]) // HOUR)
        return Reading(
            interpolate(unix, self.times, self.wind),
            interpolate(unix, self.times, self.gust),
            self.rain[ending],
            self.snow[ending],
        )


def _parse(place):
    h = place["hourly"]
    # Models publish fewer hours at the far end of the forecast; keep only complete ones.
    rows = zip(h["time"], h["wind_speed_10m"], h["wind_gusts_10m"], h["rain"], h["showers"], h["snowfall"])
    full = [row for row in rows if None not in row]
    if not full:
        raise PlannerError("No forecast is available for part of this trip.", 502)
    times, wind, gust, rain, showers, snow = map(list, zip(*full))
    return Forecast(place["timezone"], times, wind, gust, [a + b for a, b in zip(rain, showers)], snow)


def _fetch(places, first_day, last_day):
    params = {
        "latitude": ",".join(str(lat) for lat, _ in places),
        "longitude": ",".join(str(lon) for _, lon in places),
        "hourly": "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timeformat": "unixtime",
        "timezone": "auto",
        "start_date": first_day,
        "end_date": last_day,
    }
    try:
        reply = requests.get(URL, params=params, timeout=20)
    except requests.RequestException as e:
        raise PlannerError("The weather service did not answer. Please try again.", 502) from e
    if not reply.ok:
        log.warning("open-meteo %s: %s", reply.status_code, reply.text[:200])
        if reply.status_code == 429:
            raise PlannerError("The free weather service is at its limit. Try again in a minute.", 503)
        raise PlannerError("The weather service had a problem. Please try again.", 502)
    data = reply.json()
    return [_parse(p) for p in (data if isinstance(data, list) else [data])]


def forecasts(places, start, end):
    """A Forecast for each (lat, lon), covering start to end (aware datetimes).

    Places are rounded to about half a mile, far finer than the weather model's own grid, so
    routes that share a road also share its forecasts.
    """
    today = datetime.now(UTC).date()
    # A day either side, because the API reads these dates in each place's own time zone.
    first = max(start.date() - timedelta(days=1), today - timedelta(days=1)).isoformat()
    last = min(end.date() + timedelta(days=1), today + timedelta(days=FORECAST_DAYS)).isoformat()

    def key(p):
        return f"wx:{p[0]}:{p[1]}:{first}:{last}"

    rounded = [(round(lat, 2), round(lon, 2)) for lat, lon in places]
    unique = list(dict.fromkeys(rounded))
    cached = cache.get_many([key(p) for p in unique])
    found = {p: cached[key(p)] for p in unique if key(p) in cached}
    missing = [p for p in unique if p not in found]
    batches = [missing[i : i + PLACES_PER_REQUEST] for i in range(0, len(missing), PLACES_PER_REQUEST)]
    if batches:
        with ThreadPoolExecutor(4) as pool:
            for batch, got in zip(batches, pool.map(lambda b: _fetch(b, first, last), batches)):
                found.update(zip(batch, got))
        cache.set_many({key(p): found[p] for p in missing}, CACHE_SECONDS)
    return [found[p] for p in rounded]
