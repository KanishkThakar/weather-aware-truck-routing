"""The assignment's risk table and load rules. Pure functions, no I/O.

Every rule about what weather means for a truck lives in this file.
"""

from dataclasses import dataclass
from enum import IntEnum


class Level(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4


# Where each condition enters Moderate, High, Severe and No Travel.
WIND_MPH = (25, 35, 45, 55)
RAIN_IN_HR = (0.10, 0.25, 0.50, 1.00)
SNOW_IN_HR = (0.5, 1.0, 2.0, 3.0)

HEAVY_LOAD_LB = 30_000  # above this, 45-54 mph wind means No Travel
VERY_HEAVY_LOAD_LB = 40_000  # above this, 35-44 mph wind means Severe


@dataclass(frozen=True)
class Risk:
    level: Level
    cause: str  # "wind", "rain", "snow", or "" when everything is Low
    score: float  # the level plus how far the reading is into it, for the heatmap
    load_rule: bool  # True when a load rule raised the level


def _grade(value, bounds, last_is_inclusive):
    """Level and position inside it. A reading on a boundary takes the higher level.

    The one exception is the table's own wording: rain and snow are No Travel only
    *above* 1.00 and 3.0 in/hr, while wind is No Travel *from* 55 mph.
    """
    level = sum(value >= b for b in bounds[:3])
    if value > bounds[3] or (last_is_inclusive and value == bounds[3]):
        return Level.NO_TRAVEL, 4.0
    low = bounds[level - 1] if level else 0
    into = (value - low) / (bounds[level] - low)
    return Level(level), level + min(max(into, 0), 0.99)


def _grade_wind(mph, load_lb):
    level, score = _grade(mph, WIND_MPH, last_is_inclusive=True)
    if level == Level.SEVERE and load_lb > HEAVY_LOAD_LB:
        return Level.NO_TRAVEL, 4.0, True
    if level == Level.HIGH and load_lb > VERY_HEAVY_LOAD_LB:
        return Level.SEVERE, score + 1, True
    return level, score, False


def assess(wind_mph, rain_in_hr, snow_in_hr, load_lb):
    """The overall risk is the worst of the three conditions."""
    wind_level, wind_score, load_rule = _grade_wind(wind_mph, load_lb)
    graded = [
        ("wind", wind_level, wind_score, load_rule),
        ("rain", *_grade(rain_in_hr, RAIN_IN_HR, last_is_inclusive=False), False),
        ("snow", *_grade(snow_in_hr, SNOW_IN_HR, last_is_inclusive=False), False),
    ]
    cause, level, score, raised = max(graded, key=lambda g: g[2])
    return Risk(level, cause if level > Level.LOW else "", round(score, 2), raised)
