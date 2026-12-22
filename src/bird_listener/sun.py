"""Sunrise and sunset, worked out from the location alone.

BirdNET-Go stores these too, but only for days it has already seen, and only in
its own database. The formula needs neither and is within 3 minutes of the astral package.
See https://en.wikipedia.org/wiki/Sunrise_equation
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from math import acos, asin, cos, degrees, floor, pi, radians, sin
from typing import NamedTuple


class SunTimes(NamedTuple):
    sunrise: datetime
    sunset: datetime


def sun_times(day: date, lat: float, lon: float) -> SunTimes:
    """Sunrise and sunset on ``day``, as naive local times like the rest of the app."""
    # Days since noon UTC on 2000-01-01, at the Sun's mean noon for this longitude.
    noon = (day - date(2000, 1, 1)).days + 0.0008 - lon / 360
    anomaly = radians((357.5291 + 0.98560028 * noon) % 360)
    center = 1.9148 * sin(anomaly) + 0.02 * sin(2 * anomaly) + 0.0003 * sin(3 * anomaly)
    ecliptic_lon = radians((degrees(anomaly) + center + 180 + 102.9372) % 360)
    transit = noon + 0.0053 * sin(anomaly) - 0.0069 * sin(2 * ecliptic_lon)

    declination = asin(sin(ecliptic_lon) * sin(radians(23.4397)))
    # -0.833 degrees: the Sun's top edge touches the horizon, allowing for refraction.
    cos_hour_angle = (sin(radians(-0.833)) - sin(radians(lat)) * sin(declination)) / (
        cos(radians(lat)) * cos(declination)
    )
    # Near the poles the Sun may not rise or set; treat that as a day of 0 or 24 hours.
    half_day = acos(max(-1.0, min(1.0, cos_hour_angle))) / (2 * pi)
    return SunTimes(_to_local(transit - half_day), _to_local(transit + half_day))


def _to_local(days_since_2000: float) -> datetime:
    epoch = datetime(2000, 1, 1, 12, tzinfo=timezone.utc).timestamp()
    return datetime.fromtimestamp(floor(epoch + days_since_2000 * 86400))
