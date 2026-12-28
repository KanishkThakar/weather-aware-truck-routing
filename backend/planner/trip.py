"""Puts routes, weather and the risk rules together, then picks a route."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from . import routing, weather
from .errors import PlannerError
from .geo import simplify
from .risk import Level, Risk, assess

DRAWN_LINE_TOLERANCE_MI = 0.06
# Leaves room inside the 15-day forecast for the longest trip and the 48-hour heatmap.
LATEST_DEPARTURE_DAYS = 12


@dataclass(frozen=True)
class Checkpoint:
    mile: float
    lat: float
    lon: float
    eta: datetime  # local time at the checkpoint
    miles_covered: float  # the stretch of road this checkpoint speaks for
    reading: weather.Reading
    risk: Risk


@dataclass(frozen=True)
class Summary:
    miles_by_level: dict
    average_risk: float  # 0 (Low) to 4 (No Travel), weighted by miles
    worst: Level

    @property
    def can_travel(self):
        return self.worst < Level.NO_TRAVEL


def checkpoint_miles(total, every):
    """0, every, 2*every ... and always the destination."""
    marks = [i * every for i in range(int(total // every) + 1)]
    if total - marks[-1] < 1 and len(marks) > 1:
        marks.pop()  # do not put two checkpoints on top of each other at the end
    return [*marks, total]


def miles_covered(marks):
    """Each checkpoint covers the road up to halfway to its neighbours. Adds up to the trip."""
    halfway = [(a + b) / 2 for a, b in zip(marks, marks[1:])]
    edges = [marks[0], *halfway, marks[-1]]
    return [b - a for a, b in zip(edges, edges[1:])]


def summarize(checkpoints):
    by_level = {level: 0.0 for level in Level}
    for c in checkpoints:
        by_level[c.risk.level] += c.miles_covered
    total = sum(by_level.values())
    average = sum(level * miles for level, miles in by_level.items()) / total
    return Summary(by_level, average, max(c.risk.level for c in checkpoints))


def preference(summary, hours):
    """Sort key: smaller is better. A route with No Travel weather always loses to one without.
    Then the assignment's order: Severe miles, High miles, average risk, travel time.

    Miles are compared to the nearest mile and average risk to two decimals, so a rounding
    crumb cannot outrank a real difference further down the list.
    """
    miles = summary.miles_by_level
    return (
        round(miles[Level.NO_TRAVEL]),
        round(miles[Level.SEVERE]),
        round(miles[Level.HIGH]),
        round(summary.average_risk, 2),
        hours,
    )


def explain(best, others):
    """One sentence: which rule decided it."""
    if not best["summary"].can_travel:
        return "Every route has No Travel weather at the time you would reach it. Do not leave at this time."
    if not others:
        return "This is the only route found."
    runner_up = min(others, key=lambda r: r["key"])
    names = ("No Travel miles", "Severe miles", "High-risk miles", "average risk", "driving time")
    decided = next((i for i in range(5) if best["key"][i] != runner_up["key"][i]), 4)
    mine, theirs = best["key"][decided], runner_up["key"][decided]
    if decided == 4:
        minutes = round((theirs - mine) * 60)
        return (
            f"Weather risk is equal on the best routes, and this one is {minutes} min faster than the next."
        )
    unit = "" if decided == 3 else " mi"
    return (
        f"Fewest {names[decided]}: {mine:g}{unit}, against {theirs:g}{unit} on the next best route.".replace(
            "Fewest average risk", "Lowest average risk"
        )
    )


def _localize(departure, timezone):
    """The driver types a wall-clock time; it means local time at the origin."""
    return departure.replace(tzinfo=ZoneInfo(timezone))


def plan_trip(origin, destination, departure, load_lb, every_miles):
    """`departure` is a naive datetime, local to the origin. Returns a JSON-ready dict."""
    now = datetime.now(UTC)
    rough = departure.replace(tzinfo=UTC)  # right to within a day, enough to ask for weather
    if rough < now - timedelta(days=1):
        raise PlannerError("The departure time is in the past.")
    if rough > now + timedelta(days=LATEST_DEPARTURE_DAYS):
        raise PlannerError(
            f"Choose a departure within {LATEST_DEPARTURE_DAYS} days, so the forecast covers the trip."
        )

    routes = routing.find_routes(origin, destination, load_lb)
    marks = [checkpoint_miles(r.miles, every_miles) for r in routes]
    spots = [r.position_at(m) for r, ms in zip(routes, marks) for m in ms]
    slowest = max(r.hours for r in routes)
    found = iter(weather.forecasts([origin, *spots], rough, rough + timedelta(hours=slowest)))

    leaves = _localize(departure, next(found).timezone)
    if leaves < now - timedelta(hours=1):
        raise PlannerError("The departure time is in the past.")

    results = []
    names = routing.names(routes)
    for number, (route, miles) in enumerate(zip(routes, marks)):
        checkpoints = []
        for mile, covered in zip(miles, miles_covered(miles)):
            forecast = next(found)
            eta = leaves.astimezone(UTC) + timedelta(hours=route.hours_at(mile))
            reading = forecast.at(eta.timestamp())
            risk = assess(reading.wind_mph, reading.rain_in_hr, reading.snow_in_hr, load_lb)
            lat, lon = route.position_at(mile)
            local = eta.astimezone(ZoneInfo(forecast.timezone))
            checkpoints.append(Checkpoint(mile, lat, lon, local, covered, reading, risk))
        summary = summarize(checkpoints)
        results.append(
            {
                "id": number,
                "name": names[number],
                "route": route,
                "checkpoints": checkpoints,
                "summary": summary,
                "key": preference(summary, route.hours),
            }
        )

    ranked = sorted(results, key=lambda r: r["key"])
    best, others = ranked[0], ranked[1:]
    return {
        "departure": leaves.isoformat(),
        "load_lb": load_lb,
        "every_miles": every_miles,
        "recommended": best["id"] if best["summary"].can_travel else None,
        "least_risky": best["id"],
        "reason": explain(best, others),
        "routes": [_route_json(r, rank) for rank, r in enumerate(ranked, start=1)],
    }


def _route_json(result, rank):
    route, summary = result["route"], result["summary"]
    line = simplify(list(zip(route.lats, route.lons)), DRAWN_LINE_TOLERANCE_MI)
    return {
        "id": result["id"],
        "rank": rank,
        "name": result["name"],
        "truck_profile": route.truck_profile,
        "miles": round(route.miles, 1),
        "hours": round(route.hours, 3),
        "arrival": result["checkpoints"][-1].eta.isoformat(),
        "average_risk": round(summary.average_risk, 2),
        "worst_level": summary.worst,
        "can_travel": summary.can_travel,
        "miles_by_level": [round(summary.miles_by_level[level], 1) for level in Level],
        "line": [[round(lon, 5), round(lat, 5)] for lat, lon in line],
        "checkpoints": [_checkpoint_json(c) for c in result["checkpoints"]],
    }


def _checkpoint_json(c):
    return {
        "mile": round(c.mile, 1),
        "lat": round(c.lat, 5),
        "lon": round(c.lon, 5),
        "eta": c.eta.isoformat(),
        "timezone": c.eta.tzname(),
        "wind_mph": round(c.reading.wind_mph, 1),
        "gust_mph": round(c.reading.gust_mph, 1),
        "rain_in_hr": round(c.reading.rain_in_hr, 3),
        "snow_in_hr": round(c.reading.snow_in_hr, 2),
        "level": c.risk.level,
        "cause": c.risk.cause,
        "load_rule": c.risk.load_rule,
    }
