from django.test import SimpleTestCase

from planner.risk import Level, assess

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = Level


class RiskTable(SimpleTestCase):
    """Each number is a boundary, or just beside one, in the assignment's table."""

    def check(self, condition, cases, load=20_000):
        for value, expected in cases:
            reading = {"wind_mph": 0, "rain_in_hr": 0, "snow_in_hr": 0, condition: value}
            with self.subTest(condition=condition, value=value, load=load):
                self.assertEqual(assess(**reading, load_lb=load).level, expected)

    def test_wind(self):
        self.check("wind_mph", [(0, LOW), (24.9, LOW), (25, MODERATE), (34.9, MODERATE), (35, HIGH)])
        self.check("wind_mph", [(44.9, HIGH), (45, SEVERE), (54.9, SEVERE), (55, NO_TRAVEL), (90, NO_TRAVEL)])

    def test_rain(self):
        self.check("rain_in_hr", [(0.09, LOW), (0.10, MODERATE), (0.24, MODERATE), (0.25, HIGH)])
        self.check("rain_in_hr", [(0.49, HIGH), (0.50, SEVERE), (1.00, SEVERE), (1.01, NO_TRAVEL)])

    def test_snow(self):
        self.check("snow_in_hr", [(0.49, LOW), (0.5, MODERATE), (1.0, HIGH), (1.99, HIGH)])
        self.check("snow_in_hr", [(2.0, SEVERE), (3.0, SEVERE), (3.01, NO_TRAVEL)])

    def test_load_rules_start_above_the_stated_weight(self):
        self.check("wind_mph", [(45, SEVERE), (54.9, SEVERE)], load=30_000)
        self.check("wind_mph", [(45, NO_TRAVEL), (54.9, NO_TRAVEL)], load=30_001)
        self.check("wind_mph", [(35, HIGH), (44.9, HIGH)], load=40_000)
        self.check("wind_mph", [(35, SEVERE), (44.9, SEVERE), (34.9, MODERATE)], load=40_001)
        self.check("wind_mph", [(55, NO_TRAVEL)], load=0)

    def test_load_does_not_change_rain_or_snow(self):
        self.check("rain_in_hr", [(0.3, HIGH)], load=60_000)
        self.check("snow_in_hr", [(1.5, HIGH)], load=60_000)

    def test_worst_condition_wins_and_is_named(self):
        risk = assess(wind_mph=30, rain_in_hr=0.6, snow_in_hr=0, load_lb=0)
        self.assertEqual((risk.level, risk.cause), (SEVERE, "rain"))
        self.assertEqual(assess(5, 0, 0, 0).cause, "")

    def test_score_always_agrees_with_the_level(self):
        for load in (0, 35_000, 45_000):
            for tenth in range(0, 700):
                risk = assess(tenth / 10, tenth / 600, tenth / 200, load)
                self.assertEqual(int(risk.score), risk.level, (tenth, load))
