"""Stand-ins for the outside services, so tests are fast and give the same answer every time."""

from collections import Counter
from datetime import UTC, datetime, timedelta

from planner.routing import Route
from planner.weather import Forecast


def straight_route(miles, hours, lat=40.0, highway="I-80"):
    """Due east along one line of latitude at a steady speed."""
    return Route(
        [lat, lat],
        [-100.0, -100.0 + miles / 53],
        [0.0, miles],
        [0.0, miles],
        [0.0, hours],
        Counter({highway: miles}),
    )


def steady_forecast(wind=5.0, rain=0.0, snow=0.0, timezone="America/Chicago"):
    start = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(days=2)
    times = [int((start + timedelta(hours=h)).timestamp()) for h in range(24 * 12)]
    n = len(times)
    return Forecast(timezone, times, [wind] * n, [wind] * n, [rain] * n, [snow] * n)
