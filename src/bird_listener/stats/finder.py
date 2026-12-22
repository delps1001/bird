"""Find the day's most unusual bird statistics.

A few stat templates ("most since", "first since", "longest streak", ...) are
tried on every bird. Each result is scored by how many earlier days it stands
out from: something not seen in the previous ``n`` recorded days has a chance of
about 1 in ``n + 1``, so it scores ``log2(n + 1)``. That puts every template on
one scale.

Three properties of the data shape the comparisons:

* Counts are detections, not birds, so activity is measured in distinct clock
  hours in which a bird was heard.
* Models differ in how much they detect. Each comparison uses only models that
  ran for the whole period compared (see :func:`_eras`). A claim must also hold for
  everything logged by any model, so that nothing in the database contradicts it.
* Days when the microphone was off, or on only briefly, say nothing about
  absence. They are never counted as quiet days.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median
from typing import Iterable, NamedTuple

YARD = "yard"  # subject of stats about all birds together

_MIN_DAYS = 14  # shortest look-back worth mentioning
_NEW_SPECIES_MIN_DAYS = 30  # early on, every bird is new
_ONE_DAY = timedelta(days=1)


class Heard(NamedTuple):
    """One detection, as the finder needs it. ``at`` is naive local time."""

    bird: str
    model_id: int
    at: datetime


@dataclass(frozen=True)
class Stat:
    kind: str
    subject: str  # a bird's common name, or YARD
    text: str  # one full sentence-like line
    score: float
    headline: str = ""  # the same claim in two parts, for a display
    detail: str = ""


def _bits(days: int) -> float:
    return math.log2(days + 1)


def _day(d: date, today: date) -> str:
    text = f"{d:%B} {d.day}"
    return text if d.year == today.year else f"{text}, {d.year}"


def _plural(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


class _History:
    """Per-day activity up to and including ``today``, for one set of models."""

    def __init__(self, heard: Iterable[Heard], today: date) -> None:
        self.today = today
        self.hours: dict[str, dict[date, set[int]]] = defaultdict(lambda: defaultdict(set))
        # First detection from 4 AM on; anything earlier is a night call, not a first song.
        self.first_at: dict[str, dict[date, datetime]] = defaultdict(dict)
        self.count: dict[date, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        active: dict[date, set[int]] = defaultdict(set)
        for bird, _, at in heard:
            day = at.date()
            self.hours[bird][day].add(at.hour)
            self.count[day][bird] += 1
            active[day].add(at.hour)
            first = self.first_at[bird].get(day)
            if at.hour >= 4 and (first is None or at < first):
                self.first_at[bird][day] = at
        # A day counts as recorded when birds were heard in at least 60% of the usual
        # number of hours. Judge against nearby days: winter days are shorter.
        self.recorded: set[date] = set()
        for day, day_hours in active.items():
            nearby = [len(h) for d, h in active.items() if abs((d - day).days) <= 15]
            if len(day_hours) >= 0.6 * median(nearby):
                self.recorded.add(day)
        self.past = sorted((d for d in self.recorded if d < today), reverse=True)

    def n_hours(self, bird: str, day: date) -> int:
        return len(self.hours[bird].get(day, ()))

    def heard_days(self, bird: str) -> list[date]:
        """Days before today with the bird, newest first."""
        return sorted((d for d in self.hours[bird] if d < self.today), reverse=True)


def _eras(heard: list[Heard], today: date) -> list[list[Heard]]:
    """Split the history into comparable stretches, longest first.

    Each stretch starts when a model started, and keeps only the models that were
    already running then and still ran within the last day.
    """
    first: dict[int, date] = {}
    last: dict[int, date] = {}
    for _, model, at in heard:
        day = at.date()
        first[model] = min(day, first.get(model, day))
        last[model] = max(day, last.get(model, day))
    eras = []
    for start in sorted(set(first.values())):
        models = {m for m in first if first[m] <= start and last[m] >= today - _ONE_DAY}
        if models:
            eras.append([h for h in heard if h.model_id in models and h.at.date() >= start])
    return eras


def _since(days: list[date], matches) -> tuple[int, date | None]:
    """Count days (newest first) before the first that ``matches``, and return that day."""
    for n, day in enumerate(days):
        if matches(day):
            return n, day
    return len(days), None


def _extreme(what: str, since: date | None, today: date) -> str:
    return f"{what} since {_day(since, today)}" if since else f"{what} on record"


def _bird_stats(h: _History, logged: _History, whole: _History, bird: str) -> list[Stat]:
    """Stats for one bird.

    ``h`` holds comparable models and ``logged`` every model, both cut off at the
    time of day of the summary. ``whole`` holds every model and full earlier days: a
    bird heard late last night was heard, and a record must beat full days too.
    """
    today, out = h.today, []
    x, x_logged = h.n_hours(bird, today), logged.n_hours(bird, today)
    heard_days = whole.heard_days(bird)

    if x and not heard_days:
        if len(h.past) >= _NEW_SPECIES_MIN_DAYS:
            out.append(Stat("new", bird, f"First {bird} ever recorded here", _bits(len(h.past)) + 2, "First ever", "never recorded here before"))
        return out
    if not heard_days:
        return out

    if x:
        previous = heard_days[0]
        n = sum(1 for d in h.past if d > previous)
        if n >= _MIN_DAYS:
            day = _day(previous, today)
            out.append(Stat("comeback", bird, f"First {bird} since {day}", _bits(n), "It\u2019s back", f"first since {day}"))

        n, since = _since(h.past, lambda d: h.n_hours(bird, d) >= x or whole.n_hours(bird, d) >= x_logged)
        if x >= 3 and n >= _MIN_DAYS and len(heard_days) >= 5:
            out.append(Stat(
                "most", bird,
                f"{bird} heard in {x_logged} different hours, {_extreme('the most', since, today)}",
                _bits(n), f"Active {x_logged} hours", _extreme("the most", since, today),
            ))

        streak, day = 1, today - _ONE_DAY
        while whole.n_hours(bird, day):
            streak, day = streak + 1, day - _ONE_DAY
        if streak == 30 or (streak >= 50 and streak % 25 == 0):
            out.append(Stat("streak", bird, f"{bird} heard {streak} days in a row", _bits(streak),
                            f"{streak} days in a row", f"every day since {_day(day + _ONE_DAY, today)}"))

        morning = whole.first_at[bird].get

        # In spring each dawn is a little earlier than the last, so ask for a clear margin.
        def about_as_early(day: date) -> bool:
            return morning(day).time() <= (first + timedelta(minutes=10)).time()

        first = morning(today)
        if first and first.hour < 10:
            comparable = [d for d in heard_days if morning(d)]
            n, since = _since(comparable, about_as_early)
            if n >= _MIN_DAYS:
                clock = first.strftime("%I:%M %p").lstrip("0")
                out.append(Stat(
                    "earliest", bird,
                    f"First {bird} at {clock}, {_extreme('the earliest', since, today)}",
                    _bits(n) - 1, f"Up at {clock}", _extreme("the earliest", since, today),
                ))

    # Quiet days only mean something for a bird that is usually around.
    recent = h.past[:_MIN_DAYS]
    if today in h.recorded and len(recent) == _MIN_DAYS:
        usual = median(h.n_hours(bird, d) for d in recent)
        if x_logged:
            n, since = _since(h.past, lambda d: h.n_hours(bird, d) <= x or logged.n_hours(bird, d) <= x_logged)
        else:
            n, since = _since(h.past, lambda d: not whole.n_hours(bird, d))
        # x_logged > 0 with x == 0: only a newer model heard it, so nothing can be said.
        if n >= _MIN_DAYS and usual >= 3 and (x or not x_logged):
            if x == 0:
                detail = _extreme("the first miss", since, today)
                text, headline = f"No {bird} today, {detail}", "Not heard"
            else:
                detail = _extreme("the fewest", since, today)
                headline = f"Active only {_plural(x_logged, 'hour')}"
                text = f"{bird} heard in only {_plural(x_logged, 'hour')}, {detail}"
            out.append(Stat("fewest", bird, text, _bits(n) - 0.5, headline, detail))
    return out


def _leaders(h: _History, day: date) -> set[str]:
    """The birds heard in the most hours that day; several when tied."""
    most = max((h.n_hours(b, day) for b in h.count[day]), default=0)
    return {b for b in h.count[day] if h.n_hours(b, day) == most}


def _yard_stats(h: _History, logged: _History, whole: _History) -> list[Stat]:
    today, out = h.today, []
    x, x_logged = len(h.count[today]), len(logged.count[today])
    if x:
        n, since = _since(h.past, lambda d: len(h.count[d]) >= x or len(whole.count[d]) >= x_logged)
        if n >= _MIN_DAYS:
            detail = _extreme("the most", since, today)
            out.append(Stat("species", YARD, f"{x_logged} species, {detail}", _bits(n) + 0.5, f"{x_logged} species", detail))
        n, since = _since(h.past, lambda d: len(h.count[d]) <= x or len(logged.count[d]) <= x_logged)
        if n >= _MIN_DAYS and today in h.recorded:
            detail = _extreme("the fewest", since, today)
            headline = f"Only {x_logged} species"
            out.append(Stat("species", YARD, f"{headline}, {detail}", _bits(n), headline, detail))

        leaders = _leaders(h, today)
        if len(leaders) == 1 and leaders == _leaders(whole, today):
            (leader,) = leaders
            n, since = _since(h.past, lambda d: leader in _leaders(h, d) | _leaders(whole, d))
            if n >= _MIN_DAYS and h.n_hours(leader, today) >= 3:
                when = f"for the first time since {_day(since, today)}" if since else "for the first time"
                out.append(Stat("leader", leader, f"{leader} was the most-heard bird {when}", _bits(n),
                                "Most-heard bird", when))

    # New birds in a week, against every earlier week once the first month has passed.
    # Only birds the comparable models know: a new model recognizes more species.
    firsts = [min(whole.hours[bird]) for bird, days in h.hours.items() if days]

    def new_in_week(end: date) -> int:
        return sum(1 for f in firsts if end - timedelta(days=7) < f <= end)

    if h.past:
        settled = [d for d in h.past if (d - h.past[-1]).days >= _NEW_SPECIES_MIN_DAYS + 7]
        x = new_in_week(today)
        # Report it on the day it happens, not on each of the following days.
        if x >= 2 and today in firsts:
            n, since = _since(settled, lambda d: new_in_week(d) >= x)
            if n >= _MIN_DAYS:
                out.append(Stat(
                    "new_week", YARD,
                    f"{x} new species in a week, {_extreme('the most', since, today)}", _bits(n) + 1,
                    f"{x} new this week", _extreme("the most", since, today),
                ))
    return out


def find_stats(heard: Iterable[Heard], as_of: datetime) -> list[Stat]:
    """Every notable stat for the day of ``as_of``, most unusual first.

    Earlier days are cut off at the same clock time as ``as_of``, so a summary made
    at sunset does not call the day quiet just because it isn't over.
    """
    today, cutoff = as_of.date(), as_of.time()
    heard = [h for h in heard if h.at <= as_of]
    whole = _History(heard, today)
    heard = [h for h in heard if h.at.time() <= cutoff]
    logged = _History(heard, today)

    best: dict[tuple[str, str], Stat] = {}
    for era in _eras(heard, today):
        history = _History(era, today)
        stats = _yard_stats(history, logged, whole)
        for bird in list(history.hours):
            stats += _bird_stats(history, logged, whole, bird)
        for stat in stats:
            key = (stat.kind, stat.subject)
            # Eras come longest first, so a shorter one only fills in what is missing.
            best.setdefault(key, stat)
    return sorted(best.values(), key=lambda s: (-s.score, s.subject, s.kind))


def day_facts(heard: Iterable[Heard], as_of: datetime) -> list[Stat]:
    """Plain facts about the day, to fill the space on a day with few notable stats."""
    today = _History((h for h in heard if h.at.date() == as_of.date() and h.at <= as_of), as_of.date())
    count = today.count[today.today]
    if not count:
        return []
    leader = max(count, key=lambda b: (today.n_hours(b, today.today), count[b], b))
    n_hours = today.n_hours(leader, today.today)
    hours = _plural(n_hours, "different hour")
    tied = len(_leaders(today, today.today)) > 1
    birds_at: dict[int, int] = defaultdict(int)
    for days in today.hours.values():
        for hour in days[today.today]:
            birds_at[hour] += 1
    busiest = max(birds_at, key=lambda hour: (birds_at[hour], -hour))
    clock = f"{busiest % 12 or 12} {'AM' if busiest < 12 else 'PM'}"
    return [
        Stat("species", YARD, f"{len(count)} species heard", 0, f"{len(count)} species", "heard in all"),
        Stat("most", leader, f"{leader} was around the most, in {hours}", 0,
             f"Active {_plural(n_hours, 'hour')}", "tied for the most" if tied else "the most of any bird"),
        Stat("busiest_hour", "hour", f"Busiest around {clock}, with {birds_at[busiest]} species", 0,
             f"Busiest at {clock}", f"{birds_at[busiest]} species that hour"),
    ]


def summarize(heard: list[Heard], as_of: datetime, limit: int = 4) -> list[Stat]:
    """The lines for one day: its best stats, or at least three with plain facts.

    Leaves out what the day before already reported.
    """
    before = find_stats(heard, as_of - _ONE_DAY)
    picks = pick_stats(find_stats(heard, as_of), limit, already_shown=pick_stats(before, limit))
    if len(picks) < 3:
        picks = pick_stats(picks + day_facts(heard, as_of), min(3, limit))
    return picks


def pick_stats(
    stats: list[Stat], limit: int = 4, already_shown: Iterable[Stat] = ()
) -> list[Stat]:
    """Choose a varied few: one per subject, at most two of a kind, no repeats."""
    seen = {(s.kind, s.subject) for s in already_shown}
    picked: list[Stat] = []
    for stat in stats:
        if len(picked) == limit:
            break
        if (stat.kind, stat.subject) in seen:
            continue
        if any(p.subject == stat.subject for p in picked):
            continue
        if sum(p.kind == stat.kind for p in picked) >= 2:
            continue
        picked.append(stat)
    return picked
