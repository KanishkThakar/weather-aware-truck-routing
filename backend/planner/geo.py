"""Small geometry helpers. Points are (lat, lon) in degrees; distances are miles."""

from bisect import bisect_right
from math import asin, atan2, cos, degrees, hypot, pi, radians, sin, sqrt

EARTH_MI = 3958.8


def miles_between(a, b):
    lat1, lon1, lat2, lon2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_MI * asin(sqrt(h))


def offset_point(a, b, side_miles):
    """The midpoint of a-b, moved sideways: positive is right of the direction of travel."""
    lat1, lon1, lat2, lon2 = map(radians, (*a, *b))
    x, y = cos(lat2) * cos(lon2 - lon1), cos(lat2) * sin(lon2 - lon1)
    lat = atan2(sin(lat1) + sin(lat2), hypot(cos(lat1) + x, y))
    lon = lon1 + atan2(y, cos(lat1) + x)
    heading = atan2(
        sin(lon2 - lon) * cos(lat2), cos(lat) * sin(lat2) - sin(lat) * cos(lat2) * cos(lon2 - lon)
    )
    bearing, d = heading + pi / 2, side_miles / EARTH_MI
    lat_o = asin(sin(lat) * cos(d) + cos(lat) * sin(d) * cos(bearing))
    lon_o = lon + atan2(sin(bearing) * sin(d) * cos(lat), cos(d) - sin(lat) * sin(lat_o))
    return degrees(lat_o), degrees(lon_o)


def interpolate(x, xs, ys):
    """Linear interpolation of y at x. xs must be ascending; ends are clamped."""
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect_right(xs, x)
    x0, x1 = xs[i - 1], xs[i]
    return ys[i - 1] + (ys[i] - ys[i - 1]) * ((x - x0) / (x1 - x0))


def decode_polyline(text, precision=6):
    points, i, lat, lon = [], 0, 0, 0
    while i < len(text):
        delta = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(text[i]) - 63
                i += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            delta.append(~(result >> 1) if result & 1 else result >> 1)
        lat, lon = lat + delta[0], lon + delta[1]
        points.append((lat / 10**precision, lon / 10**precision))
    return points


def simplify(points, tolerance_miles):
    """Douglas-Peucker, iterative. Keeps the drawn line within the tolerance of the real one."""
    if len(points) < 3:
        return list(points)
    k = cos(radians(points[len(points) // 2][0]))
    flat = [(lon * k * 69.17, lat * 69.17) for lat, lon in points]
    keep, stack = {0, len(points) - 1}, [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (x0, y0), (x1, y1) = flat[first], flat[last]
        dx, dy = x1 - x0, y1 - y0
        length2 = dx * dx + dy * dy
        worst, at = 0.0, None
        for i in range(first + 1, last):
            x, y = flat[i]
            t = min(1, max(0, ((x - x0) * dx + (y - y0) * dy) / length2)) if length2 else 0
            d = hypot(x - x0 - t * dx, y - y0 - t * dy)
            if d > worst:
                worst, at = d, i
        if worst > tolerance_miles:
            keep.add(at)
            stack += [(first, at), (at, last)]
    return [points[i] for i in sorted(keep)]
