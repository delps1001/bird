from __future__ import annotations

from datetime import date, datetime, timedelta

from bird_listener.stats.finder import YARD, Heard, Stat, day_facts, find_stats, pick_stats

START = date(2026, 4, 1)
CARDINAL, WREN, OWL = "Northern Cardinal", "Carolina Wren", "Barred Owl"


def day_of(n: int) -> date:
    return START + timedelta(days=n)


def heard(bird: str, n: int, hours, model: int = 1, minute: int = 30) -> list[Heard]:
    d = day_of(n)
    return [Heard(bird, model, datetime(d.year, d.month, d.day, h, minute)) for h in hours]


def background(days, model: int = 1) -> list[Heard]:
    """A wren all day, every day: shows that the microphone was on."""
    return [e for n in days for e in heard(WREN, n, range(7, 19), model)]


def stats_on(events, n: int, hour: int = 23, minute: int = 59) -> dict[tuple[str, str], Stat]:
    d = day_of(n)
    found = find_stats(events, datetime(d.year, d.month, d.day, hour, minute))
    return {(s.kind, s.subject): s for s in found}


def test_most_since_names_the_day_that_matched():
    ev = background(range(41))
    for n in range(40):
        ev += heard(CARDINAL, n, range(8, 18) if n == 5 else range(8, 11))
    ev += heard(CARDINAL, 40, range(8, 17))
    stat = stats_on(ev, 40)[("most", CARDINAL)]
    assert stat.text == "Northern Cardinal heard in 9 different hours, the most since April 6"


def test_most_on_record():
    ev = background(range(41))
    for n in range(40):
        ev += heard(CARDINAL, n, range(8, 11))
    ev += heard(CARDINAL, 40, range(8, 17))
    assert stats_on(ev, 40)[("most", CARDINAL)].text.endswith("the most on record")


def test_many_detections_in_one_hour_are_not_a_record():
    ev = background(range(41))
    for n in range(40):
        ev += heard(CARDINAL, n, range(8, 11))
    for minute in range(60):
        ev += heard(CARDINAL, 40, [8], minute=minute)
    assert ("most", CARDINAL) not in stats_on(ev, 40)


def test_a_new_model_does_not_set_records():
    ev = background(range(41))
    for n in range(41):
        ev += heard(CARDINAL, n, range(8, 11))
    ev += background([39, 40], model=2) + heard(CARDINAL, 40, range(6, 20), model=2)
    ev += heard(OWL, 40, [20, 21, 22], model=2)
    found = stats_on(ev, 40)
    assert ("most", CARDINAL) not in found
    assert ("new", OWL) not in found


def test_outage_days_do_not_count_towards_a_comeback():
    on = [*range(0, 20), *range(60, 65)]
    ev = background(on) + heard(OWL, 10, [21]) + heard(OWL, 64, [21])
    # 53 days apart, but only 13 recorded days in between.
    assert ("comeback", OWL) not in stats_on(ev, 64)


def test_comeback():
    ev = background(range(41)) + heard(OWL, 5, [21]) + heard(OWL, 40, [21])
    assert stats_on(ev, 40)[("comeback", OWL)].text == "First Barred Owl since April 6"


def test_partial_day_is_not_a_quiet_day():
    ev = background(range(40)) + heard(WREN, 40, [20])
    assert ("fewest", WREN) not in stats_on(ev, 40)


def test_first_miss_of_a_regular_bird():
    ev = background(range(41))
    for n in range(40):
        ev += heard(CARDINAL, n, range(8, 13))
    assert stats_on(ev, 40)[("fewest", CARDINAL)].text == (
        "No Northern Cardinal today, the first miss on record"
    )


def test_streak_breaks_on_a_missing_day():
    assert ("streak", WREN) in stats_on(background(range(30)), 29)
    assert ("streak", WREN) not in stats_on(background([n for n in range(30) if n != 20]), 29)


def test_new_species_needs_a_month_of_history():
    assert ("new", OWL) in stats_on(background(range(41)) + heard(OWL, 40, [21]), 40)
    assert ("new", OWL) not in stats_on(background(range(21)) + heard(OWL, 20, [21]), 20)


def test_earlier_days_are_cut_off_at_the_same_time():
    ev = background(range(41))
    for n in range(40):
        ev += heard(CARDINAL, n, [8, 9, 10, 18, 19, 20])
    ev += heard(CARDINAL, 40, [8, 9, 10])
    # By 5 PM this is a normal day. Only a finished day can be a quiet one.
    assert ("fewest", CARDINAL) not in stats_on(ev, 40, 17, 0)
    assert ("fewest", CARDINAL) in stats_on(ev, 40)


def test_a_bird_heard_late_last_night_is_not_back():
    ev = background(range(41)) + heard(OWL, 5, [21]) + heard(OWL, 39, [21]) + heard(OWL, 40, [16])
    assert ("comeback", OWL) not in stats_on(ev, 40, 17, 0)
    assert ("new", OWL) not in stats_on(ev, 40, 17, 0)


def test_a_record_must_beat_whole_days():
    ev = background(range(41))
    for n in range(40):
        ev += heard(CARDINAL, n, range(8, 21) if n == 30 else [8, 9])
    ev += heard(CARDINAL, 40, range(7, 17))
    assert stats_on(ev, 40, 17, 0).get(("most", CARDINAL)) is None


def test_pick_is_varied_and_skips_repeats():
    s = [
        Stat("most", "A", "", 9), Stat("comeback", "A", "", 8), Stat("most", "B", "", 7),
        Stat("most", "C", "", 6), Stat("species", YARD, "", 5), Stat("streak", "D", "", 4),
    ]
    picked = pick_stats(s, limit=4, already_shown=[s[2]])
    assert [(p.kind, p.subject) for p in picked] == [
        ("most", "A"), ("most", "C"), ("species", YARD), ("streak", "D"),
    ]


def test_a_sighting_by_a_newer_model_ends_an_absence():
    ev = background(range(41)) + background(range(35, 41), model=2)
    ev += heard(OWL, 5, [21]) + heard(OWL, 38, [21], model=2) + heard(OWL, 40, [21])
    assert ("comeback", OWL) not in stats_on(ev, 40)


def test_a_bird_only_a_newer_model_heard_is_not_a_miss():
    ev = background(range(41))
    for n in range(40):
        ev += heard(CARDINAL, n, range(8, 13))
    ev += heard(CARDINAL, 40, [8], model=2)
    assert ("fewest", CARDINAL) not in stats_on(ev, 40)


def test_a_tied_bird_is_not_the_most_heard():
    ev = background(range(40)) + heard(WREN, 40, range(7, 16))
    assert ("leader", CARDINAL) not in stats_on(ev + heard(CARDINAL, 40, range(7, 16)), 40)
    assert ("leader", CARDINAL) in stats_on(ev + heard(CARDINAL, 40, range(7, 17)), 40)


def test_earliest_needs_a_clear_margin():
    ev = background(range(41))
    for n in range(40):
        ev += heard(CARDINAL, n, [6], minute=30)
    assert ("earliest", CARDINAL) not in stats_on(ev + heard(CARDINAL, 40, [6], minute=25), 40)
    assert ("earliest", CARDINAL) in stats_on(ev + heard(CARDINAL, 40, [6], minute=5), 40)


def test_a_night_call_does_not_hide_an_early_morning():
    ev = background(range(41))
    for n in range(40):
        ev += heard(CARDINAL, n, [0, 5] if n == 20 else [8])
    ev += heard(CARDINAL, 40, [7])
    assert stats_on(ev, 40)[("earliest", CARDINAL)].text.endswith("the earliest since April 21")


def test_day_facts():
    ev = heard(WREN, 0, [8, 9, 13]) + heard(CARDINAL, 0, [13]) + heard(OWL, 1, [21])
    end = datetime(2026, 4, 1, 23, 59)
    assert [f.text for f in day_facts(ev, end)] == [
        "2 species heard",
        "Carolina Wren was around the most, in 3 different hours",
        "Busiest around 1 PM, with 2 species",
    ]
