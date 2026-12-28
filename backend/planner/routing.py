"""Three truck routes between two points.

Roads and drive times come from Valhalla's truck profile, which knows truck speeds and
weight limits. Its public server refuses trips over 1,500 km, so longer ones are cut into
stages at points along an OSRM route and joined again. If Valhalla is busy, OSRM's general
road profile stands in for it, and the route is marked so the page can say so.
"""

import logging
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import requests

from .errors import PlannerError
from .geo import decode_polyline, interpolate, miles_between, offset_point

log = logging.getLogger(__name__)

VALHALLA_URL = "https://valhalla1.openstreetmap.de/route"
OSRM_URL = "https://router.project-osrm.org/route/v1/driving/"
HEADERS = {"User-Agent": "weather-aware-truck-routing-demo"}

ROUTE_COUNT = 3
EMPTY_TRUCK_LB = 35_000  # tractor and trailer; the user's load goes on top
METERS_PER_MILE = 1609.344
MAX_TRIP_MI = 3_500
MAX_STAGE_MI = 850  # straight-line; safely under the server's 1,500 km
STAGE_MI = 700  # road miles per stage on a long trip
# How far to push a detour sideways, as a share of the straight-line distance. Every detour is
# a request to a shared public server, so the extra ones run only if we are short of routes.
DETOURS = (0.08, -0.08)
EXTRA_DETOURS = (0.18, -0.18, 0.30, -0.30)
SLOWEST_VS_FASTEST = (1.35, 1.75)  # preferred limit, then the limit if we are short of routes
SLOWNESS_WEIGHT = 2  # 10% slower counts as much as 20% more shared road
SAME_ROAD_SHARE = 0.85  # more shared road than this is not a real alternative
HIGHWAY = re.compile(r"(I|US) (\d+[A-Z]?)")


@dataclass(eq=False)
class Route:
    lats: list
    lons: list
    point_miles: list  # miles from the start at each point
    knot_miles: list  # miles and hours at each turn; speed is steady in between
    knot_hours: list
    highways: Counter  # road name -> miles
    truck_profile: bool = True  # False when the general road profile stood in

    @property
    def miles(self):
        return self.knot_miles[-1]

    @property
    def hours(self):
        return self.knot_hours[-1]

    def position_at(self, mile):
        return (
            interpolate(mile, self.point_miles, self.lats),
            interpolate(mile, self.point_miles, self.lons),
        )

    def hours_at(self, mile):
        return interpolate(mile, self.knot_miles, self.knot_hours)


def join(routes):
    first, *rest = routes
    for r in rest:
        d, h = first.miles, first.hours
        first = Route(
            first.lats + r.lats[1:],
            first.lons + r.lons[1:],
            first.point_miles + [d + m for m in r.point_miles[1:]],
            first.knot_miles + [d + m for m in r.knot_miles[1:]],
            first.knot_hours + [h + t for t in r.knot_hours[1:]],
            first.highways + r.highways,
            first.truck_profile and r.truck_profile,
        )
    return first


def _build(points, steps, truck_profile=True):
    """A Route from its line and its (miles, hours, road names) steps."""
    along = [0.0]
    for a, b in zip(points, points[1:]):
        along.append(along[-1] + miles_between(a, b))
    knot_miles, knot_hours, highways = [0.0], [0.0], Counter()
    for miles, hours, roads in steps:
        if not miles and not hours:
            continue
        knot_miles.append(knot_miles[-1] + miles)
        knot_hours.append(knot_hours[-1] + hours)
        road = next(filter(None, map(HIGHWAY.match, roads)), None)
        if road:  # "I 80 West" and "I 80" are the same road
            highways["-".join(road.groups())] += miles
    scale = knot_miles[-1] / along[-1] if along[-1] else 1
    lats, lons = map(list, zip(*points))
    return Route(lats, lons, [m * scale for m in along], knot_miles, knot_hours, highways, truck_profile)


def _valhalla(places, load_lb, alternates=0):
    """Truck routes through the given places, best first. Middle places are passed, not stopped at."""
    locations = [{"lat": lat, "lon": lon} for lat, lon in places]
    for via in locations[1:-1]:
        via |= {"type": "through", "radius": 5000, "search_filter": {"min_road_class": "primary"}}
    body = {
        "locations": locations,
        "costing": "truck",
        "costing_options": {"truck": {"weight": round((EMPTY_TRUCK_LB + load_lb) / 2204.62, 1)}},
        "alternates": alternates,
        "units": "miles",
    }
    reply = None
    for wait in (1, 2, None):
        try:
            reply = requests.post(VALHALLA_URL, json=body, headers=HEADERS, timeout=12)
        except requests.RequestException as e:
            log.warning("valhalla did not answer: %s", e)
            break
        if reply.status_code != 429 or wait is None:
            break
        time.sleep(wait)
    if reply is not None and reply.status_code == 400:
        raise PlannerError("No truck route was found between these places.", 422)
    if reply is None or not reply.ok:
        log.warning("valhalla unavailable (%s), using osrm", reply and reply.status_code)
        return [_osrm(places)]
    data = reply.json()
    trips = [data["trip"], *(a["trip"] for a in data.get("alternates", []))]
    return [join([_parse_leg(leg) for leg in t["legs"]]) for t in trips]


def _parse_leg(leg):
    steps = ((m["length"], m["time"] / 3600, m.get("street_names", [])) for m in leg["maneuvers"])
    return _build(decode_polyline(leg["shape"]), steps)


def _ask_osrm(places, **params):
    path = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in places)
    try:
        reply = requests.get(OSRM_URL + path, params=params, headers=HEADERS, timeout=12)
        data = reply.json()
    except (requests.RequestException, ValueError) as e:
        raise PlannerError("The routing services are busy. Please try again in a minute.", 502) from e
    if data.get("code") != "Ok":
        raise PlannerError("No road route was found between these places.", 422)
    return data["routes"][0]


def _osrm(places):
    found = _ask_osrm(places, overview="full", steps="true")
    steps = (
        (s["distance"] / METERS_PER_MILE, s["duration"] / 3600, re.split("; ?", s.get("ref", "")))
        for leg in found["legs"]
        for s in leg["steps"]
    )
    return _build(decode_polyline(found["geometry"], precision=5), steps, truck_profile=False)


def _stage_points(places):
    """Points about every STAGE_MI along the road, so each stage is short enough for Valhalla."""
    points = decode_polyline(_ask_osrm(places, overview="simplified")["geometry"], precision=5)
    along = [0.0]
    for a, b in zip(points, points[1:]):
        along.append(along[-1] + miles_between(a, b))
    stages = int(along[-1] // STAGE_MI) + 1
    lats, lons = zip(*points)
    cuts = [along[-1] * i / stages for i in range(1, stages)]
    middle = [(interpolate(c, along, lats), interpolate(c, along, lons)) for c in cuts]
    return [places[0], *middle, places[-1]]


def _routes_through(places, load_lb, alternates=0):
    if sum(map(miles_between, places, places[1:])) <= MAX_STAGE_MI:
        return _valhalla(places, load_lb, alternates)
    stops = _stage_points(places)
    with ThreadPoolExecutor(2) as pool:
        stages = pool.map(lambda ends: _valhalla(ends, load_lb)[0], zip(stops, stops[1:]))
        return [join(list(stages))]


def _cells(route):
    """The roughly 3-mile map squares a route passes through."""
    step = max(route.miles / 400, 1)
    spots = (route.position_at(i * step) for i in range(int(route.miles / step) + 1))
    return {(round(lat / 0.05), round(lon / 0.05)) for lat, lon in spots}


def _shared(cells, others):
    near = {(x + i, y + j) for x, y in others for i in (-1, 0, 1) for j in (-1, 0, 1)}
    return len(cells & near) / len(cells)


def choose_distinct(candidates, count=ROUTE_COUNT):
    """The fastest route, then the others that best balance new road against extra time."""
    pool = sorted(candidates, key=lambda r: r.hours)
    chosen, cells = pool[:1], {id(r): _cells(r) for r in pool}
    for limit in SLOWEST_VS_FASTEST:
        while len(chosen) < count:
            scored = [
                (shared + SLOWNESS_WEIGHT * (r.hours / pool[0].hours - 1), r)
                for r in pool
                if r not in chosen
                and r.hours <= limit * pool[0].hours
                and (shared := max(_shared(cells[id(r)], cells[id(c)]) for c in chosen)) <= SAME_ROAD_SHARE
            ]
            if not scored:
                break
            chosen.append(min(scored, key=lambda s: s[0])[1])
    return sorted(chosen, key=lambda r: r.hours)


def names(routes):
    """Each route's main highway, then the one that most sets it apart from the other routes."""
    result = []
    for route in routes:
        others = [r.highways for r in routes if r is not route]
        main = [road for road, miles in route.highways.most_common(1) if miles >= 0.1 * route.miles]
        unique = {road: m - max((o[road] for o in others), default=0) for road, m in route.highways.items()}
        special = max(unique, key=unique.get, default=None)
        if special and special not in main and unique[special] >= 0.03 * route.miles:
            main.append(special)
        result.append("Via " + " and ".join(main) if main else "Local roads")
    return result


def find_routes(origin, destination, load_lb):
    straight = miles_between(origin, destination)
    if straight < 1:
        raise PlannerError("Origin and destination are the same place.")
    if straight > MAX_TRIP_MI:
        raise PlannerError("These places are too far apart to drive.")

    def detour(share):
        try:
            via = offset_point(origin, destination, share * straight)
            return _routes_through([origin, via, destination], load_lb)
        except PlannerError as e:  # a detour that lands in a lake is not the user's problem
            log.info("detour %s skipped: %s", share, e.message)
            return []

    with ThreadPoolExecutor(3) as pool:
        direct = pool.submit(_routes_through, [origin, destination], load_lb, 2)
        sideways = [pool.submit(detour, s) for s in DETOURS]
        candidates = direct.result() + [r for f in sideways for r in f.result()]
        chosen = choose_distinct(candidates)
        if len(chosen) < ROUTE_COUNT:
            candidates += [r for found in pool.map(detour, EXTRA_DETOURS) for r in found]
            chosen = choose_distinct(candidates)
    return chosen
