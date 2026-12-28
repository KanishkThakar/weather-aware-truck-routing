"""HTTP in, HTTP out. Input is checked here; everything else is in trip.py and heatmap.py."""

import json
import logging
from datetime import datetime
from functools import wraps

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import geocode, heatmap, trip
from .errors import PlannerError

log = logging.getLogger(__name__)
SAMPLE_MILES = (10, 25, 50)
MAX_LOAD_LB = 60_000
MAX_LINE_POINTS = 400


def json_api(view):
    @wraps(view)
    def wrapped(request):
        try:
            return JsonResponse(view(request))
        except PlannerError as e:
            return JsonResponse({"error": e.message}, status=e.status)
        except Exception:
            log.exception("unexpected error in %s", view.__name__)
            return JsonResponse({"error": "Something went wrong. Please try again."}, status=500)

    return wrapped


def _body(request):
    try:
        data = json.loads(request.body)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise PlannerError("The request must be a JSON object.")
    return data


def _number(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise PlannerError(f"{name} must be a number from {low:,} to {high:,}.")
    return value


def _place(value, name):
    if not isinstance(value, dict):
        raise PlannerError(f"{name} is missing.")
    return (
        _number(value.get("lat"), f"{name} latitude", -90, 90),
        _number(value.get("lon"), f"{name} longitude", -180, 180),
    )


def _time(value, name):
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError) as e:
        raise PlannerError(f"{name} is not a valid date and time.") from e


@require_GET
@json_api
def places(request):
    text = request.GET.get("q", "").strip()[:120]
    return {"places": geocode.search(text) if len(text) >= 2 else []}


@csrf_exempt  # no cookies or logins, so there is nothing to forge
@require_POST
@json_api
def plan(request):
    data = _body(request)
    departure = _time(data.get("departure"), "Departure")
    if departure.tzinfo:
        raise PlannerError("Send the departure as local time at the origin, without a time zone.")
    if data.get("every_miles") not in SAMPLE_MILES:
        raise PlannerError("Sample the weather every 10, 25 or 50 miles.")
    return trip.plan_trip(
        _place(data.get("origin"), "Origin"),
        _place(data.get("destination"), "Destination"),
        departure,
        _number(data.get("load_lb"), "Load weight", 0, MAX_LOAD_LB),
        data["every_miles"],
    )


@csrf_exempt
@require_POST
@json_api
def corridor(request):
    data = _body(request)
    departure = _time(data.get("departure"), "Departure")
    if not departure.tzinfo:
        raise PlannerError("Departure needs a time zone here.")
    lines = data.get("lines")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 3:
        raise PlannerError("Send one to three route lines.")
    for line in lines:
        if not isinstance(line, list) or not 2 <= len(line) <= MAX_LINE_POINTS:
            raise PlannerError(f"Each line needs 2 to {MAX_LINE_POINTS} points.")
    checked = [
        [_place(dict(zip(("lon", "lat"), p)) if isinstance(p, list) else None, "Point") for p in line]
        for line in lines
    ]
    return heatmap.build(checked, departure, _number(data.get("load_lb"), "Load weight", 0, MAX_LOAD_LB))
