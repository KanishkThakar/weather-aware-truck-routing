from unittest.mock import patch

import requests
from django.core.cache import cache
from django.test import SimpleTestCase

from planner import geocode
from planner.errors import PlannerError

PHOTON = {
    "features": [
        {"properties": {"name": "Reno", "state": "Nevada", "countrycode": "US"}, "geometry": {"coordinates": [-119.8, 39.5]}},
        {"properties": {"housenumber": "1", "street": "Main St", "city": "Reno"}, "geometry": {"coordinates": [-119.9, 39.6]}},
        {"properties": {"name": "Reno", "state": "Nevada", "countrycode": "US"}, "geometry": {"coordinates": [0, 0]}},
    ]
}  # fmt: skip
OPEN_METEO = {
    "results": [
        {"name": "Reno", "admin1": "Nevada", "country_code": "US", "latitude": 39.5, "longitude": -119.8}
    ]
}


class Search(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_labels_and_first_of_each_name(self):
        with patch("planner.geocode._get", return_value=PHOTON):
            found = geocode.search("reno")
        self.assertEqual([p["label"] for p in found], ["Reno, Nevada, US", "1 Main St, Reno"])
        self.assertEqual(found[0]["lat"], 39.5)

    def test_falls_back_when_the_first_service_is_down(self):
        with patch("planner.geocode._get", side_effect=[requests.Timeout(), OPEN_METEO]):
            self.assertEqual(geocode.search("reno, nv")[0]["label"], "Reno, Nevada, US")

    def test_both_down_is_a_readable_error(self):
        with patch("planner.geocode._get", side_effect=requests.Timeout()), self.assertRaises(PlannerError):
            geocode.search("reno")
