from __future__ import annotations

import time as clock
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from bird_listener.config import Config
from bird_listener.display.views import VIEW_NAMES, create_view
from bird_listener.orchestrator import Orchestrator
from bird_listener.persistence.models import Detection
from bird_listener.persistence.repository import SQLiteDetectionRepository
from bird_listener.schedule import load_schedule
from bird_listener.sun import sun_times

VIEWS = ("a", "b", "c", "night")
RALEIGH = (35.88, -78.72)
REST = '\n[[show]]\nviews = ["a"]\n'


SUN_TABLE = [  # from the astral package
    ("2026-03-08", "07:35", "19:16"),
    ("2026-06-21", "05:59", "20:34"),
    ("2026-09-22", "07:03", "19:11"),
    ("2026-12-22", "07:22", "17:05"),
]


def _load(tmp_path: Path, text: str):
    path = tmp_path / "views.toml"
    path.write_text(text)
    return load_schedule(path, VIEWS, *RALEIGH)


def _at(hhmm: str, day: int = 22) -> datetime:
    return datetime.strptime(f"2026-12-{day} {hhmm}", "%Y-%m-%d %H:%M")


@pytest.mark.parametrize(
    "hhmm, view",
    [("17:59", "a"), ("18:00", "night"), ("23:59", "night"), ("00:00", "night"), ("05:59", "night"), ("06:00", "a")],
)
def test_hours_past_midnight(tmp_path, hhmm, view) -> None:
    s = _load(tmp_path, '[[show]]\nviews = ["night"]\nfrom = "18:00"\nto = "6:00"\n' + REST)
    assert s.view_at(_at(hhmm)) == view


@pytest.mark.parametrize("hhmm, view", [("08:59", "a"), ("09:00", "b"), ("11:59", "b"), ("12:00", "a")])
def test_hours_within_a_day(tmp_path, hhmm, view) -> None:
    s = _load(tmp_path, '[[show]]\nviews = ["b"]\nfrom = "09:00"\nto = "12:00"\n' + REST)
    assert s.view_at(_at(hhmm)) == view


def test_first_matching_rule_wins(tmp_path) -> None:
    s = _load(
        tmp_path,
        '[[show]]\nviews = ["b"]\nfrom = "09:00"\nto = "10:00"\n'
        '[[show]]\nviews = ["c"]\nfrom = "08:00"\nto = "12:00"\n' + REST,
    )
    assert [s.view_at(_at(t)) for t in ("08:30", "09:30", "10:30")] == ["c", "b", "c"]


def test_all_day_rotation_gives_each_view_an_equal_turn(tmp_path) -> None:
    s = _load(tmp_path, '[[show]]\nviews = ["a", "b", "c"]\nevery = "25m"\n')
    # 25 minutes doesn't divide a day, so this also checks that midnight cuts no turn short.
    start = _at("20:00")
    shown = [s.view_at(start + timedelta(minutes=m)) for m in range(600)]
    turns = [[shown[0], 0]]
    for view in shown:
        if view != turns[-1][0]:
            turns.append([view, 0])
        turns[-1][1] += 1
    assert {length for _, length in turns[1:-1]} == {25}
    order = "".join(view for view, _ in turns)
    assert order in "abc" * 20


def test_rotation_within_hours_starts_with_the_first_view(tmp_path) -> None:
    s = _load(tmp_path, '[[show]]\nviews = ["b", "c"]\nevery = "2h"\nfrom = "21:00"\nto = "05:00"\n' + REST)
    times = [("21:00", 22), ("22:59", 22), ("23:00", 22), ("00:59", 23), ("01:00", 23), ("03:00", 23), ("05:00", 23)]
    assert [s.view_at(_at(*t)) for t in times] == ["b", "b", "c", "c", "b", "c", "a"]


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "at least one"),
        ("show = 3", "at least one"),
        ("[[show]", "views.toml"),
        ('[[shows]]\nviews = ["a"]', "unknown setting 'shows'"),
        ('[[show]]\nviews = ["a"]\nform = "18:00"', "rule 1: unknown setting 'form'"),
        ('[[show]]\nviews = ["zebra"]', "rule 1: unknown view 'zebra'"),
        ('[[show]]\nviews = "a"', "list of view names"),
        ("[[show]]\nviews = []", "list of view names"),
        ('[[show]]\nviews = ["a"]\nfrom = "18:00"' + REST, "go together"),
        ('[[show]]\nviews = ["a"]\nfrom = "18:00"\nto = "18:00"' + REST, "same time"),
        ('[[show]]\nviews = ["a"]\nfrom = "25:00"\nto = "18:00"' + REST, "'25:00' is not a time"),
        ('[[show]]\nviews = ["a"]\nfrom = "6pm"\nto = "18:00"' + REST, "'6pm' is not a time"),
        ('[[show]]\nviews = ["a", "b"]', "'every' is needed"),
        ('[[show]]\nviews = ["a"]\nevery = "5m"', "'every' is needed"),
        ('[[show]]\nviews = ["a", "b"]\nevery = "0m"', "not an interval"),
        ('[[show]]\nviews = ["a", "b"]\nevery = 30', "not an interval"),
        ('[[show]]\nviews = ["a"]\nfrom = "09:00"\nto = "18:00"', "rest of the day"),
        ('[[show]]\nviews = ["a"]' + REST, "rule 1 covers the whole day"),
    ],
)
def test_mistakes_are_explained(tmp_path, text, message) -> None:
    with pytest.raises(ValueError, match=message):
        _load(tmp_path, text)


@pytest.fixture
def eastern(monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")
    clock.tzset()
    yield
    monkeypatch.undo()
    clock.tzset()


@pytest.mark.parametrize("day, sunrise, sunset", SUN_TABLE)
def test_sun_times(eastern, day, sunrise, sunset) -> None:
    day = date.fromisoformat(day)
    times = sun_times(day, *RALEIGH)
    for actual, expected in zip(times, (sunrise, sunset)):
        expected = datetime.combine(day, datetime.strptime(expected, "%H:%M").time())
        assert abs(actual - expected) <= timedelta(minutes=3)


def test_sun_times_where_the_sun_does_not_set(eastern) -> None:
    sunrise, sunset = sun_times(date(2026, 6, 21), 80, 20)
    assert sunset - sunrise == timedelta(days=1)


SUNSET_TO_SUNRISE = '[[show]]\nviews = ["night"]\nfrom = "sunset"\nto = "sunrise"\n' + REST


@pytest.mark.parametrize("day", ["2026-03-08", "2026-06-21", "2026-11-01", "2026-12-22"])
def test_sunset_to_sunrise_follows_the_seasons(eastern, tmp_path, day) -> None:
    s = _load(tmp_path, SUNSET_TO_SUNRISE)
    sunrise, sunset = sun_times(date.fromisoformat(day), *RALEIGH)
    second = timedelta(seconds=1)
    shown = [s.view_at(t) for t in (sunrise - second, sunrise, sunset - second, sunset)]
    assert shown == ["night", "a", "a", "night"]
    assert s.view_at(datetime.fromisoformat(day)) == "night"  # midnight


def test_rotation_from_sunset_is_not_reset_at_midnight(eastern, tmp_path) -> None:
    s = _load(tmp_path, '[[show]]\nviews = ["b", "c"]\nevery = "50m"\nfrom = "sunset"\nto = "sunrise"\n' + REST)
    sunset = sun_times(date(2026, 12, 22), *RALEIGH).sunset
    assert [s.view_at(sunset + timedelta(minutes=50 * n)) for n in range(14)] == ["b", "c"] * 7


def test_rule_is_skipped_when_sunset_comes_after_its_end(eastern, tmp_path) -> None:
    s = _load(tmp_path, '[[show]]\nviews = ["night"]\nfrom = "sunset"\nto = "20:00"\n' + REST)
    hours = [timedelta(hours=h) for h in range(24)]
    assert {s.view_at(datetime(2026, 6, 21) + h) for h in hours} == {"a"}
    assert s.view_at(_at("19:00")) == "night"


def test_example_file_is_valid(eastern) -> None:
    example = Path(__file__).parent.parent / "views.example.toml"
    assert load_schedule(example, VIEW_NAMES, *RALEIGH).view_at(_at("20:00")) == "scoreboard"


def test_warns_when_faster_than_the_panel_allows(tmp_path, caplog) -> None:
    _load(tmp_path, '[[show]]\nviews = ["a", "b"]\nevery = "3m"\n')
    assert not caplog.records
    _load(tmp_path, '[[show]]\nviews = ["a", "b"]\nevery = "2m"\n')
    assert "2m" in caplog.text


@pytest.mark.parametrize("name", VIEW_NAMES)
def test_every_view_can_be_built_and_drawn_in_portrait(name, db) -> None:
    repo = SQLiteDetectionRepository(db)
    if name == "stats":
        repo.get_heard = lambda: []  # only BirdNET-Go databases have it
    view = create_view(name, Config(), repo)
    assert view.render([], Path("assets/birds"), 480, 800).size == (480, 800)


def test_stats_view_explains_which_database_it_needs(db) -> None:
    with pytest.raises(ValueError, match="BirdNET-Go"):
        create_view("stats", Config(), SQLiteDetectionRepository(db))


class _View:
    max_birds = 5

    def __init__(self) -> None:
        self.calls = 0

    def render(self, birds, assets_dir, w, h):
        self.calls += 1
        return Image.new("RGB", (w, h))


class _Display:
    def show(self, image) -> None:
        pass


def test_switching_redraws_even_when_the_birds_are_the_same(db) -> None:
    repo = SQLiteDetectionRepository(db)
    now = _at("17:00")
    repo.record_detection(Detection("Barn Owl", "Tyto alba", 0.9, now))
    day, night = _View(), _View()
    orch = Orchestrator(
        Config(), repo, day, _Display(), renderer_at=lambda t: night if t.hour >= 18 else day
    )
    for hhmm in ("17:01", "17:02", "18:00", "18:01"):
        orch._render_display(_at(hhmm))
    assert (day.calls, night.calls) == (1, 1)


def test_view_can_decide_when_it_needs_redrawing(db) -> None:
    class Stats(_View):
        key = "Monday"

        def refresh_key(self, birds):
            return self.key

    view = Stats()
    orch = Orchestrator(Config(), SQLiteDetectionRepository(db), view, _Display())
    orch._render_display(_at("17:00"))
    orch._render_display(_at("17:01"))
    assert view.calls == 1
    view.key = "Tuesday"
    orch._render_display(_at("17:02"))
    assert view.calls == 2
