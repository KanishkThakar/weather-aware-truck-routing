from collections import Counter
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from planner import routing, trip
from planner.errors import PlannerError
from planner.risk import Level

from .fakes import steady_forecast, straight_route

CHICAGO = ZoneInfo("America/Chicago")


def tomorrow(hour=8):
    return (datetime.now() + timedelta(days=1)).replace(hour=hour, minute=0, second=0, microsecond=0)


class Checkpoints(SimpleTestCase):
    def test_every_n_miles_and_the_destination(self):
        self.assertEqual(trip.checkpoint_miles(112, 25), [0, 25, 50, 75, 100, 112])
        self.assertEqual(trip.checkpoint_miles(8, 25), [0, 8])

    def test_no_pair_on_top_of_each_other_at_the_end(self):
        self.assertEqual(trip.checkpoint_miles(100.4, 25), [0, 25, 50, 75, 100.4])
        self.assertEqual(trip.checkpoint_miles(100, 25), [0, 25, 50, 75, 100])

    def test_covered_miles_add_up_to_the_trip(self):
        for total in (8, 100, 112, 1016.6):
            for every in (10, 25, 50):
                covered = trip.miles_covered(trip.checkpoint_miles(total, every))
                self.assertAlmostEqual(sum(covered), total)
                self.assertTrue(all(c > 0 for c in covered))


def summary(none=0.0, severe=0.0, high=0.0, average=0.0):
    miles = {Level.LOW: 0, Level.MODERATE: 0, Level.HIGH: high, Level.SEVERE: severe, Level.NO_TRAVEL: none}
    worst = max((level for level, m in miles.items() if m), default=Level.LOW)
    return trip.Summary(miles, average, worst)


class Preference(SimpleTestCase):
    """Each case differs on one rule, and every rule below it points the other way."""

    def assertPrefers(self, better, worse):
        self.assertLess(trip.preference(*better), trip.preference(*worse))

    def test_no_travel_loses_to_everything(self):
        self.assertPrefers((summary(severe=300, average=3), 20), (summary(none=5, average=0.1), 5))

    def test_severe_miles_before_high_miles(self):
        self.assertPrefers((summary(severe=10, high=200, average=2), 20), (summary(severe=20, average=1), 5))

    def test_high_miles_before_average_risk(self):
        self.assertPrefers((summary(high=10, average=1.5), 20), (summary(high=20, average=0.5), 5))

    def test_average_risk_before_time(self):
        self.assertPrefers((summary(average=0.2), 20), (summary(average=0.4), 5))

    def test_time_breaks_the_tie(self):
        self.assertPrefers((summary(average=0.201), 5), (summary(average=0.199), 6))


class PlanTrip(SimpleTestCase):
    def plan(self, routes, weather_for, departure=None, load=20_000, every=25):
        """weather_for(lat) gives the weather of a whole route, since each has its own latitude."""

        def forecasts(places, start, end):
            return [weather_for(round(lat)) for lat, _ in places]

        with (
            patch("planner.routing.find_routes", return_value=routes),
            patch("planner.weather.forecasts", side_effect=forecasts),
        ):
            return trip.plan_trip((40, -100), (40, -90), departure or tomorrow(), load, every)

    def test_a_slower_safe_route_beats_a_faster_windy_one(self):
        fast, slow = straight_route(100, 2, lat=40), straight_route(120, 3, lat=42)
        windy = {40: steady_forecast(wind=40), 42: steady_forecast(wind=10)}
        result = self.plan([fast, slow], lambda lat: windy[lat])
        self.assertEqual(result["recommended"], 1)
        self.assertEqual(
            result["reason"], "Fewest High-risk miles: 0 mi, against 100 mi on the next best route."
        )

    def test_same_weather_goes_to_the_faster_route(self):
        result = self.plan(
            [straight_route(100, 2), straight_route(120, 3, lat=42)], lambda lat: steady_forecast()
        )
        self.assertEqual(result["recommended"], 0)
        self.assertIn("60 min faster", result["reason"])

    def test_no_route_is_recommended_when_all_are_no_travel(self):
        result = self.plan([straight_route(100, 2)], lambda lat: steady_forecast(wind=48), load=35_000)
        self.assertIsNone(result["recommended"])
        self.assertEqual(result["least_risky"], 0)
        self.assertIn("Do not leave", result["reason"])

    def test_the_same_wind_is_only_severe_with_a_light_load(self):
        result = self.plan([straight_route(100, 2)], lambda lat: steady_forecast(wind=48), load=30_000)
        self.assertEqual(result["recommended"], 0)
        self.assertEqual(result["routes"][0]["miles_by_level"], [0, 0, 0, 100, 0])

    def test_eta_is_local_and_the_departure_is_the_origins_clock(self):
        clocks = {40: steady_forecast(timezone="America/Chicago")}
        result = self.plan([straight_route(100, 4)], lambda lat: clocks[lat], departure=tomorrow(8))
        leaves = datetime.fromisoformat(result["departure"])
        self.assertEqual(leaves, tomorrow(8).replace(tzinfo=CHICAGO))
        etas = [datetime.fromisoformat(c["eta"]) for c in result["routes"][0]["checkpoints"]]
        self.assertEqual([(e - leaves).total_seconds() / 3600 for e in etas], [0, 1, 2, 3, 4])

    def test_eta_follows_speed_changes_along_the_road(self):
        route = straight_route(100, 3)
        route.knot_miles, route.knot_hours = [0, 50, 100], [0, 1, 3]  # 50 mph, then 25 mph
        result = self.plan([route], lambda lat: steady_forecast(), every=50)
        leaves = datetime.fromisoformat(result["departure"])
        etas = [datetime.fromisoformat(c["eta"]) - leaves for c in result["routes"][0]["checkpoints"]]
        self.assertEqual(etas, [timedelta(0), timedelta(hours=1), timedelta(hours=3)])

    def test_past_and_far_future_departures_are_refused(self):
        for days in (-3, 20):
            with self.subTest(days=days), self.assertRaises(PlannerError):
                self.plan(
                    [straight_route(9, 1)], lambda lat: steady_forecast(), datetime.now() + timedelta(days)
                )


class RouteNames(SimpleTestCase):
    def test_named_by_main_highway_and_what_sets_each_apart(self):
        a, b, c = (straight_route(100, 2) for _ in range(3))
        a.highways = Counter({"I-84": 60, "I-90": 35})
        b.highways = Counter({"I-84": 60, "I-82": 25, "I-90": 10})
        c.highways = Counter()
        self.assertEqual(routing.names([a, b, c]), ["Via I-84 and I-90", "Via I-84 and I-82", "Local roads"])
