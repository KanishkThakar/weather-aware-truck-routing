"""Weather on a grid around the routes, for every hour from departure to 48 hours later."""

from datetime import timedelta
from math import ceil, cos, floor, radians

from . import weather
from .geo import miles_between
from .risk import RAIN_IN_HR, SNOW_IN_HR, WIND_MPH, assess

HOURS = 48
MAX_POINTS = 130  # each one counts against the free weather service's daily limit
SMALLEST_STEP_MI = 12


def corridor_grid(lines, max_points=MAX_POINTS):
    """Evenly spaced points within reach of any route. Longer trips get wider spacing."""
    spots = [p for line in lines for p in line]
    south, north = min(p[0] for p in spots), max(p[0] for p in spots)
    west, east = min(p[1] for p in spots), max(p[1] for p in spots)
    step = SMALLEST_STEP_MI
    while True:
        dlat = step / 69
        dlon = dlat / cos(radians((south + north) / 2))
        reach = 1.5 * step
        grid = [
            (row * dlat, col * dlon)
            for row in range(floor(south / dlat) - 1, ceil(north / dlat) + 2)
            for col in range(floor(west / dlon) - 1, ceil(east / dlon) + 2)
        ]
        # Cheap test first: too many cells to be worth measuring against the routes.
        if len(grid) < 40 * max_points:
            near = [g for g in grid if any(miles_between(g, p) <= reach for p in spots)]
            if len(near) <= max_points:
                return near, step
        step *= 1.2


def build(lines, departure, load_lb):
    points, step = corridor_grid(lines)
    end = departure + timedelta(hours=HOURS)
    stamps = [(departure + timedelta(hours=h)).timestamp() for h in range(HOURS + 1)]
    cells = []
    for (lat, lon), forecast in zip(points, weather.forecasts(points, departure, end)):
        readings = [forecast.at(t) for t in stamps]
        cells.append(
            {
                "lat": round(lat, 4),
                "lon": round(lon, 4),
                "risk": [assess(r.wind_mph, r.rain_in_hr, r.snow_in_hr, load_lb).score for r in readings],
                "wind": [round(r.wind_mph) for r in readings],
                "rain": [round(r.rain_in_hr, 2) for r in readings],
                "snow": [round(r.snow_in_hr, 2) for r in readings],
            }
        )
    return {
        "departure": departure.isoformat(),
        "hours": HOURS,
        "step_miles": round(step, 1),
        "bounds": {"wind": WIND_MPH, "rain": RAIN_IN_HR, "snow": SNOW_IN_HR},
        "cells": cells,
    }
