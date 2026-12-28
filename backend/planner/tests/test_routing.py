from unittest.mock import patch

from django.test import SimpleTestCase

from planner import routing
from planner.errors import PlannerError
from planner.geo import decode_polyline, miles_between, offset_point, simplify

from .fakes import straight_route


class Geometry(SimpleTestCase):
    def test_polyline_from_googles_documentation(self):
        self.assertEqual(
            decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@", precision=5),
            [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)],
        )

    def test_known_distance(self):
        self.assertAlmostEqual(miles_between((40.7128, -74.006), (34.0522, -118.2437)), 2446, delta=3)

    def test_offset_is_sideways_from_the_middle(self):
        lat, lon = offset_point((40, -100), (40, -90), 100)  # heading east, so right is south
        self.assertAlmostEqual(lon, -95, delta=0.05)
        self.assertAlmostEqual(
            miles_between((lat, lon), offset_point((40, -100), (40, -90), 0)), 100, delta=0.5
        )
        self.assertLess(lat, 40)

    def test_simplify_keeps_corners_and_drops_the_rest(self):
        line = [(40, -100 + i / 100) for i in range(50)] + [(40 + i / 100, -99.51) for i in range(1, 50)]
        self.assertEqual(simplify(line, 0.05), [line[0], line[49], line[-1]])


class Joining(SimpleTestCase):
    def test_stages_join_without_losing_miles_or_time(self):
        whole = routing.join([straight_route(100, 2), straight_route(60, 1), straight_route(40, 1)])
        self.assertEqual((whole.miles, whole.hours), (200, 4))
        self.assertEqual(whole.hours_at(130), 2.5)
        self.assertEqual(whole.highways["I-80"], 200)

    def test_long_trips_are_cut_into_stages_the_server_accepts(self):
        ny, la = (40.71, -74.0), (34.05, -118.24)
        stops = [ny, (41, -86), (39, -100), la]
        with (
            patch("planner.routing._stage_points", return_value=stops),
            patch("planner.routing._valhalla", return_value=[straight_route(700, 12)]) as valhalla,
        ):
            (route,) = routing._routes_through([ny, la], 0)
        self.assertEqual(valhalla.call_count, 3)
        self.assertEqual((route.miles, route.hours), (2100, 36))


class ChoosingRoutes(SimpleTestCase):
    def test_near_copies_are_skipped(self):
        fast, copy = straight_route(100, 2), straight_route(100, 2.1)
        north, south = straight_route(110, 2.4, lat=41), straight_route(110, 2.5, lat=39)
        self.assertEqual(routing.choose_distinct([copy, south, fast, north]), [fast, north, south])

    def test_absurd_detours_are_skipped(self):
        fast, absurd = straight_route(100, 2), straight_route(400, 9, lat=44)
        self.assertEqual(routing.choose_distinct([fast, absurd]), [fast])

    def test_same_place_and_other_continents_are_refused(self):
        for destination in ((40.001, -100), (48, 2)):
            with self.subTest(destination=destination), self.assertRaises(PlannerError):
                routing.find_routes((40, -100), destination, 0)
