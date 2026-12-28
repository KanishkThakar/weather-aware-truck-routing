from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

from django.core.cache import cache
from django.test import SimpleTestCase

from planner import weather
from planner.errors import PlannerError
from planner.weather import Forecast


class ReadingAtATime(SimpleTestCase):
    def setUp(self):
        self.f = Forecast("UTC", [0, 3600, 7200], [10, 20, 40], [15, 25, 45], [0.0, 0.1, 0.6], [0, 1, 2])

    def test_wind_is_interpolated(self):
        self.assertEqual(self.f.at(1800).wind_mph, 15)
        self.assertEqual(self.f.at(5400).wind_mph, 30)

    def test_rain_and_snow_use_the_hour_that_contains_the_time(self):
        """A total stamped 02:00 fell between 01:00 and 02:00."""
        self.assertEqual(self.f.at(3601).rain_in_hr, 0.6)
        self.assertEqual(self.f.at(3600).rain_in_hr, 0.1)
        self.assertEqual(self.f.at(1).snow_in_hr, 1)

    def test_outside_the_forecast_is_an_error_not_a_guess(self):
        for t in (-1, 7201):
            with self.assertRaises(PlannerError):
                self.f.at(t)


def reply_for(n, status=200):
    hourly = {
        "time": [0, 3600, 7200],
        "wind_speed_10m": [1, 2, None],
        "wind_gusts_10m": [1, 2, 3],
        "rain": [0.1, 0.1, 0],
        "showers": [0, 0.2, 0],
        "snowfall": [0, 0, 0],
    }
    place = {"timezone": "UTC", "hourly": hourly}
    return Mock(ok=status == 200, status_code=status, text="", json=lambda: [place] * n if n > 1 else place)


class Fetching(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.now = datetime.now(UTC)

    def get(self, places):
        return weather.forecasts(places, self.now, self.now + timedelta(hours=5))

    def test_showers_count_as_rain_and_incomplete_hours_are_dropped(self):
        with patch("planner.weather.requests.get", return_value=reply_for(1)):
            f = self.get([(40, -100)])[0]
        self.assertEqual(f.times, [0, 3600])
        self.assertAlmostEqual(f.rain[1], 0.3)

    def test_shared_and_repeated_places_are_fetched_once(self):
        with patch("planner.weather.requests.get", return_value=reply_for(2)) as get:
            self.assertEqual(len(self.get([(40, -100), (41, -100), (40.001, -100.001)])), 3)
            self.get([(41, -100)])
        self.assertEqual(get.call_count, 1)

    def test_rate_limit_becomes_a_readable_message(self):
        with (
            patch("planner.weather.requests.get", return_value=reply_for(1, status=429)),
            self.assertRaises(PlannerError) as caught,
        ):
            self.get([(40, -100)])
        self.assertEqual(caught.exception.status, 503)
