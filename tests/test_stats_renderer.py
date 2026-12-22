from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from bird_listener.display.stats_renderer import StatsRenderer
from bird_listener.persistence.models import BirdSummary
from bird_listener.stats import Heard

ASSETS = Path(__file__).resolve().parents[1] / "assets" / "birds"
EVENING = datetime(2026, 6, 10, 19, 0)


class FakeSource:
    def __init__(self, heard):
        self.heard, self.calls = heard, 0

    def get_heard(self):
        self.calls += 1
        return self.heard


def history():
    ev = []
    for back in range(40):
        day = EVENING.replace(hour=0) - timedelta(days=back)
        ev += [Heard("Carolina Wren", 1, day.replace(hour=h)) for h in range(7, 19)]
    ev += [Heard("Killdeer", 1, EVENING.replace(hour=9)), Heard("Barred Owl", 1, EVENING.replace(hour=5))]
    ev.append(Heard("Barred Owl", 1, EVENING - timedelta(days=33)))
    return ev


def bird(name, count=1):
    return BirdSummary(name, name, count, 1, 0.9, EVENING)


BIRDS = [bird("Killdeer"), bird("Barred Owl", 2), bird("Carolina Wren", 40)]


@pytest.mark.parametrize("size", [(480, 800), (800, 480)])
def test_renders_at_panel_size(size):
    view = StatsRenderer(FakeSource(history()), inset=0.07, now=lambda: EVENING)
    image = view.render(BIRDS, ASSETS, *size)
    assert image.size == size
    assert len(image.getcolors(maxcolors=1 << 20)) > 2


def test_renders_without_any_birds():
    view = StatsRenderer(FakeSource([]), now=lambda: EVENING)
    assert view.render([], ASSETS, 480, 800).size == (480, 800)


def test_morning_sums_up_yesterday():
    morning = (EVENING + timedelta(days=1)).replace(hour=8)
    view = StatsRenderer(FakeSource(history()), now=lambda: morning)
    day, stats, _ = view.refresh_key(BIRDS)
    assert day == EVENING.date()
    assert "First Killdeer ever recorded here" in stats


def test_rarest_bird_is_not_shown_twice():
    view = StatsRenderer(FakeSource(history()), now=lambda: EVENING)
    # The Killdeer and the owl already have rows of their own.
    assert view.refresh_key(BIRDS)[2] == ("Also rare", "Carolina Wren")


def test_history_is_read_at_most_every_ten_minutes():
    now = [EVENING]
    source = FakeSource(history())
    view = StatsRenderer(source, now=lambda: now[0])
    view.refresh_key(BIRDS)
    now[0] += timedelta(minutes=9)
    view.render(BIRDS, ASSETS, 480, 800)
    assert source.calls == 1
    now[0] += timedelta(minutes=2)
    view.refresh_key(BIRDS)
    assert source.calls == 2
