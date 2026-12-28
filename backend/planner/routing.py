"""Three truck routes between two points.

Roads and drive times come from Valhalla's truck profile, which knows truck speeds and
weight limits. Its public server refuses trips over 1,500 km, so longer ones are cut into
stages at points along an OSRM route and joined again.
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
MAX_TRIP_MI = 3_500
MAX_STAGE_MI = 850  # straight-line; safely under the server's 1,500 km
STAGE_MI = 700  # road miles per stage on a long trip
# How far to push a detour sideways, as a share of the straight-line distance.
DETOUR_ROUNDS = ((0.18, -0.18), (0.08, -0.08, 0.30, -0.30))
SLOWEST_VS_FASTEST = (1.35, 1.75)  # preferred limit, then the limit if we are short of routes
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

    @property
    def name(self):
        top = [road for road, miles in self.highways.most_common(2) if miles >= 0.1 * self.miles]
        return "Via " + " and ".join(top) if top else "Local roads"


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
        )
    return first


def _parse_leg(leg):
    points = decode_polyline(leg["shape"])
    along = [0.0]
    for a, b in zip(points, points[1:]):
        along.append(along[-1] + miles_between(a, b))
    knot_miles, knot_hours, highways = [0.0], [0.0], Counter()
    for m in leg["maneuvers"]:
        if not m["length"] and not m["time"]:
            continue
        knot_miles.append(knot_miles[-1] + m["length"])
        knot_hours.append(knot_hours[-1] + m["time"] / 3600)
        road = next(filter(None, map(HIGHWAY.match, m.get("street_names", []))), None)
        if road:  # "I 80 West" and "I 80" are the same road
            highways["-".join(road.groups())] += m["length"]
    scale = knot_miles[-1] / along[-1] if along[-1] else 1
    return Route(*map(list, zip(*points)), [m * scale for m in along], knot_miles, knot_hours, highways)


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
    for attempt in range(3):
        try:
            reply = requests.post(VALHALLA_URL, json=body, headers=HEADERS, timeout=20)
        except requests.RequestException as e:
            raise PlannerError("The routing service did not answer. Please try again.", 502) from e
        if reply.status_code != 429:
            break
        time.sleep(1 + attempt)
    if reply.status_code == 400:
        raise PlannerError("No truck route was found between these places.", 422)
    if not reply.ok:
        log.warning("valhalla %s: %s", reply.status_code, reply.text[:200])
        raise PlannerError("The routing service is busy. Please try again in a minute.", 502)
    data = reply.json()
    trips = [data["trip"], *(a["trip"] for a in data.get("alternates", []))]
    return [join([_parse_leg(leg) for leg in t["legs"]]) for t in trips]


def _stage_points(places):
    """Points about every STAGE_MI along the road, so each stage is short enough for Valhalla."""
    path = ";".join(f"{lon:.5f},{lat:.5f}" for lat, lon in places)
    try:
        reply = requests.get(OSRM_URL + path, params={"overview": "simplified"}, headers=HEADERS, timeout=20)
        points = decode_polyline(reply.json()["routes"][0]["geometry"], precision=5)
    except (requests.RequestException, ValueError, LookupError) as e:
        raise PlannerError("No road route was found between these places.", 422) from e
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
    return [join([_valhalla([a, b], load_lb)[0] for a, b in zip(stops, stops[1:])])]


def _cells(route):
    """The roughly 3-mile map squares a route passes through."""
    step = max(route.miles / 400, 1)
    spots = (route.position_at(i * step) for i in range(int(route.miles / step) + 1))
    return {(round(lat / 0.05), round(lon / 0.05)) for lat, lon in spots}


def _shared(cells, others):
    near = {(x + i, y + j) for x, y in others for i in (-1, 0, 1) for j in (-1, 0, 1)}
    return len(cells & near) / len(cells)


def choose_distinct(candidates, count=ROUTE_COUNT):
    """The fastest route, then whichever others share the least road with those already chosen."""
    pool = sorted(candidates, key=lambda r: r.hours)
    chosen, cells = pool[:1], {id(r): _cells(r) for r in pool}
    for limit in SLOWEST_VS_FASTEST:
        while len(chosen) < count:
            scored = [
                (max(_shared(cells[id(r)], cells[id(c)]) for c in chosen), r.hours, r)
                for r in pool
                if r not in chosen and r.hours <= limit * pool[0].hours
            ]
            best = min(scored, key=lambda s: s[:2], default=None)
            if best is None or best[0] > SAME_ROAD_SHARE:
                break
            chosen.append(best[2])
    return sorted(chosen, key=lambda r: r.hours)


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

    with ThreadPoolExecutor(4) as pool:
        direct = pool.submit(_routes_through, [origin, destination], load_lb, 2)
        sideways = [pool.submit(detour, s) for s in DETOUR_ROUNDS[0]]
        candidates = direct.result() + [r for f in sideways for r in f.result()]
        chosen = choose_distinct(candidates)
        if len(chosen) < ROUTE_COUNT:
            candidates += [r for found in pool.map(detour, DETOUR_ROUNDS[1]) for r in found]
            chosen = choose_distinct(candidates)
    return chosen
