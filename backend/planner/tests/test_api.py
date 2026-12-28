import json
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.test import SimpleTestCase

from planner import heatmap
from planner.geo import miles_between

from .fakes import steady_forecast, straight_route


def body(**changes):
    leaves = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%dT%H:00")
    place = {"lat": 40, "lon": -100}
    return {
        "origin": place, "destination": {"lat": 40, "lon": -98}, "departure": leaves,
        "load_lb": 42_000, "every_miles": 25, **changes,
    }  # fmt: skip


class Api(SimpleTestCase):
    def post(self, path, data):
        with (
            patch("planner.routing.find_routes", return_value=[straight_route(100, 2)]),
            patch("planner.weather.forecasts", side_effect=lambda p, *_: [steady_forecast(wind=36)] * len(p)),
        ):
            return self.client.post(f"/api/{path}", json.dumps(data), content_type="application/json")

    def test_plan(self):
        reply = self.post("plan", body())
        self.assertEqual(reply.status_code, 200)
        checkpoint = reply.json()["routes"][0]["checkpoints"][1]
        self.assertEqual((checkpoint["mile"], checkpoint["level"], checkpoint["cause"]), (25, 3, "wind"))
        self.assertTrue(checkpoint["load_rule"])

    def test_bad_input_gets_a_readable_400(self):
        bad = [
            {"origin": None}, {"origin": {"lat": 91, "lon": 0}}, {"load_lb": -1}, {"load_lb": "heavy"},
            {"load_lb": True}, {"every_miles": 5}, {"departure": "soon"}, {"departure": None},
            {"departure": "2030-01-01T00:00+00:00"},
        ]  # fmt: skip
        for change in bad:
            with self.subTest(change=change):
                reply = self.post("plan", body(**change))
                self.assertEqual(reply.status_code, 400)
                self.assertTrue(reply.json()["error"])
        for raw in ("", "[]", "{"):
            reply = self.client.post("/api/plan", raw, content_type="application/json")
            self.assertEqual(reply.status_code, 400)

    def test_heatmap_covers_departure_to_48_hours(self):
        leaves = datetime.now(UTC).replace(microsecond=0).isoformat()
        line = [[-100, 40], [-99, 40], [-98, 40]]
        reply = self.post("heatmap", {"lines": [line], "departure": leaves, "load_lb": 0})
        self.assertEqual(reply.status_code, 200)
        self.assertEqual({len(c["risk"]) for c in reply.json()["cells"]}, {49})

    def test_heatmap_rejects_bad_lines(self):
        leaves = datetime.now(UTC).isoformat()
        for lines in (None, [], [[[0, 0]]], [[[0, 0], [500, 0]]], [["a", "b"]], [[[0, 0]] * 500]):
            with self.subTest(lines=str(lines)[:30]):
                reply = self.post("heatmap", {"lines": lines, "departure": leaves, "load_lb": 0})
                self.assertEqual(reply.status_code, 400)


class Grid(SimpleTestCase):
    def test_grid_stays_small_and_surrounds_the_route(self):
        for miles in (30, 300, 2800):
            r = straight_route(miles, 1)
            line = [r.position_at(miles * i / 99) for i in range(100)]
            grid, step = heatmap.corridor_grid([line])
            with self.subTest(miles=miles):
                self.assertLessEqual(len(grid), heatmap.MAX_POINTS)
                for p in line:
                    self.assertLess(min(miles_between(p, g) for g in grid), step)
