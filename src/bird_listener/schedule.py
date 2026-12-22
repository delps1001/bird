"""Which view the frame shows at a given time.

A schedule is a TOML file of ``[[show]]`` rules. The first rule whose hours
include the current time wins, so put the specific ones first::

    [[show]]
    views = ["scoreboard"]
    from = "18:00"
    to = "06:00"            # may run past midnight

    [[show]]                # no hours: the rest of the day
    views = ["focus", "fieldguide"]
    every = "30m"           # move to the next view this often

The view depends only on the clock, so a restart doesn't disturb it.
"""
from __future__ import annotations

import logging
import re
import tomllib
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)

_UNITS = {"m": "minutes", "h": "hours"}
# Fixed starting point for rotations that have no "from" time.
_ANCHOR = datetime(2000, 1, 1)
# Waveshare recommends at least this long between refreshes of the 7.3" (E) panel.
_PANEL_REFRESH = timedelta(seconds=180)


@dataclass(frozen=True)
class Rule:
    views: tuple[str, ...]
    start: time | None = None  # start and end are both set, or both None (all day)
    end: time | None = None
    every: timedelta | None = None  # set when there is more than one view

    def includes(self, now: time) -> bool:
        if self.start is None or self.end is None:
            return True
        if self.start < self.end:
            return self.start <= now < self.end
        return now >= self.start or now < self.end  # past midnight

    def view_at(self, now: datetime) -> str:
        if self.every is None:
            return self.views[0]
        began = _ANCHOR
        if self.start is not None:
            began = datetime.combine(now.date(), self.start)
            if began > now:
                began -= timedelta(days=1)
        return self.views[(now - began) // self.every % len(self.views)]


@dataclass(frozen=True)
class Schedule:
    rules: tuple[Rule, ...]

    @property
    def views(self) -> tuple[str, ...]:
        """Every view used, each once."""
        return tuple(dict.fromkeys(v for rule in self.rules for v in rule.views))

    def view_at(self, now: datetime) -> str:
        """Name of the view for ``now`` (local time)."""
        # load_schedule guarantees that the last rule covers all hours.
        rule = next(r for r in self.rules if r.includes(now.time()))
        return rule.view_at(now)


def load_schedule(path: Path, known_views: Collection[str]) -> Schedule:
    """Read a schedule file. Raises ValueError, saying which rule is wrong."""
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f"{path}: {e}") from e

    shows = data.pop("show", None)
    if data:
        raise ValueError(f"{path}: unknown setting {next(iter(data))!r}; rules start with [[show]]")
    if not isinstance(shows, list) or not shows:
        raise ValueError(f"{path}: needs at least one [[show]] rule")

    rules = []
    for number, show in enumerate(shows, start=1):
        try:
            rules.append(_parse_rule(show, known_views))
        except ValueError as e:
            raise ValueError(f"{path}: [[show]] rule {number}: {e}") from e

    all_day = [rule.start is None for rule in rules]
    if not all_day[-1]:
        raise ValueError(
            f"{path}: the last [[show]] rule must have no 'from' and 'to', "
            "so that there is a view for the rest of the day"
        )
    if any(all_day[:-1]):
        raise ValueError(
            f"{path}: [[show]] rule {all_day.index(True) + 1} covers the whole day, "
            "so the rules after it would never show; move it to the end"
        )
    return Schedule(tuple(rules))


def _parse_rule(show: object, known_views: Collection[str]) -> Rule:
    if not isinstance(show, dict):
        raise ValueError("must be a table")
    unknown = show.keys() - {"views", "from", "to", "every"}
    if unknown:
        raise ValueError(f"unknown setting {min(unknown)!r}")

    views = show.get("views")
    if not isinstance(views, list) or not views:
        raise ValueError("'views' must be a list of view names")
    for view in views:
        if view not in known_views:
            raise ValueError(f"unknown view {view!r}; choose from {', '.join(known_views)}")

    if ("from" in show) != ("to" in show):
        raise ValueError("'from' and 'to' go together")
    start = _parse_time(show["from"]) if "from" in show else None
    end = _parse_time(show["to"]) if "to" in show else None
    if start is not None and start == end:
        raise ValueError("'from' and 'to' are the same time; leave both out for all day")

    if (len(views) > 1) != ("every" in show):
        raise ValueError("'every' is needed for two or more views, and only then")
    every = _parse_interval(show["every"]) if "every" in show else None
    if every is not None and every < _PANEL_REFRESH:
        logger.warning("Switching every %s is faster than the 3 minutes advised for the e-ink panel", show["every"])
    return Rule(tuple(views), start, end, every)


def _parse_time(value: object) -> time:
    if isinstance(value, time):  # TOML also has unquoted times: 18:00:00
        return value
    if isinstance(value, str) and re.fullmatch(r"\d\d?:\d\d", value):
        try:
            return datetime.strptime(value, "%H:%M").time()
        except ValueError:
            pass
    raise ValueError(f"{value!r} is not a time; use 24-hour \"HH:MM\"")


def _parse_interval(value: object) -> timedelta:
    match = re.fullmatch(r"(\d+)([mh])", value) if isinstance(value, str) else None
    if match is None or int(match[1]) == 0:
        raise ValueError(f"{value!r} is not an interval; use minutes or hours, like \"30m\" or \"2h\"")
    return timedelta(**{_UNITS[match[2]]: int(match[1])})
