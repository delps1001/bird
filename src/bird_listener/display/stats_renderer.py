"""Stats renderer: the day's most unusual bird stats, with the rarest bird below.

Each stat is a row: the bird, a large headline ("Active 9 hours") and what makes
it unusual ("the most since April 25"). Made for a portrait frame.

Before noon it sums up the previous day; from noon on, the day so far.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Callable, Protocol

from PIL import Image

from bird_listener.display.common import load_bird_image
from bird_listener.persistence.models import BirdSummary
from bird_listener.stats import YARD, Heard, Stat, summarize
from picolay import Box, Img, Style, Text, render

_MIN_FONT = 6
# Pure panel colours only: anything in between is dithered into speckles.
_BG = (255, 255, 255)
_INK = (0, 0, 0)
_ACCENT = (255, 0, 0)
_HAIR = "\u200a"
_MAX_AGE = timedelta(minutes=10)  # finding stats reads the whole history


class HeardSource(Protocol):
    def get_heard(self) -> list[Heard]:
        ...


def _caps(text: str) -> str:
    return "  ".join(_HAIR.join(word) for word in text.upper().split())


def _line_h(size: int) -> int:
    return round(size * 1.25)


def _art(name: str, assets_dir: Path) -> Image.Image:
    art = load_bird_image(name, assets_dir)
    bbox = art.getchannel("A").getbbox()
    return art.crop(bbox) if bbox else art


class _Day:
    """What the view shows for one day."""

    def __init__(self, heard: list[Heard], as_of: datetime) -> None:
        self.date = as_of.date()
        self.stats = summarize(heard, as_of)
        hours: dict[str, set[int]] = {}
        for h in heard:
            if h.at.date() == self.date and h.at <= as_of:
                hours.setdefault(h.bird, set()).add(h.at.hour)
        self.birds = sorted(hours, key=lambda b: (-len(hours[b]), b))  # most heard first


class StatsRenderer:
    """The day's stats, one per row, over a small strip with the rarest bird."""

    max_birds = None

    def __init__(
        self,
        repository: HeardSource,
        inset: float = 0.0,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._repo = repository
        self._inset = inset
        self._now = now
        self._cached: tuple[datetime, _Day] | None = None

    def _day(self) -> _Day:
        now = self._now()
        if self._cached:
            made, day = self._cached
            # Crossing noon changes which day is shown, so it also ends the cache.
            if timedelta(0) <= now - made < _MAX_AGE and (made.hour < 12) == (now.hour < 12):
                return day
        as_of = now if now.hour >= 12 else datetime.combine(now.date() - timedelta(days=1), time.max)
        day = _Day(self._repo.get_heard(), as_of)
        self._cached = (now, day)
        return day

    def _rarest(self, day: _Day, birds: list[BirdSummary]) -> tuple[str, str] | None:
        """(label, name) for the strip. A bird already in a row above is not repeated."""
        ranked = [b.common_name for b in birds if b.common_name in day.birds]
        shown = {s.subject for s in day.stats}
        for name in ranked:
            if name not in shown:
                return ("Rarest bird" if name == ranked[0] else "Also rare", name)
        return None

    def refresh_key(self, birds: list[BirdSummary]):
        day = self._day()
        return day.date, tuple(s.text for s in day.stats), self._rarest(day, birds)

    def render(
        self,
        birds: list[BirdSummary],
        assets_dir: Path,
        width: int,
        height: int,
    ) -> Image.Image:
        day = self._day()
        pad = max(4, min(width, height) // 50)
        pad_x = pad + round(self._inset * width)
        pad_y = pad + round(self._inset * height)
        w, h = width - 2 * pad_x, height - 2 * pad_y
        unit = min(w, h)
        title_sz = max(_MIN_FONT, unit // 13)
        label_sz = max(_MIN_FONT, unit // 26)
        head_sz = max(_MIN_FONT, unit // 12)
        text_sz = max(_MIN_FONT, unit // 21)
        rule = max(1, unit // 200)
        gap = max(2, unit // 32)

        def text(content, size, tw, color=_INK, align="left"):
            return Text(content, style=Style(
                width=tw, height=_line_h(size), font_size=size, font_color=color,
                text_align=align, font_shrink=True))

        def line():
            return Box(style=Style(width=w, height=rule, background=_INK))

        def picture(art, pw, ph):
            return Img(src=art, style=Style(
                width=pw, height=ph, object_fit="contain", image_rendering="pixelated"))

        def flock(size, skip=0):
            """Four of the day's most-heard birds, for a stat about all of them."""
            shown = {s.subject for s in day.stats}
            names = ([b for b in day.birds if b not in shown] or day.birds)
            names = names[skip:skip + 4] or names[:4]
            half = (size - gap // 2) // 2
            rows = [names[:2], names[2:]]
            return Box(
                style=Style(width=size, height=size, flex_direction="column", gap=gap // 2,
                            justify_content="center", align_items="center"),
                children=[
                    Box(style=Style(height=half, flex_direction="row", gap=gap // 2),
                        children=[picture(_art(n, assets_dir), half, half) for n in row])
                    for row in rows if row
                ],
            )

        def stat_row(stat: Stat, row_h: int):
            size = min(row_h - gap, round(w * 0.27))
            is_bird = stat.kind != "busiest_hour" and stat.subject != YARD
            tw = w - size - 2 * gap
            color = _ACCENT if stat.kind == "new" else _INK
            return Box(
                style=Style(width=w, height=row_h, flex_direction="row", gap=2 * gap, align_items="center"),
                children=[
                    picture(_art(stat.subject, assets_dir), size, size) if is_bird else flock(size, skip=0 if stat.subject == YARD else 4),
                    Box(
                        style=Style(width=tw, height=_line_h(label_sz) + _line_h(head_sz) + _line_h(text_sz),
                                    flex_direction="column"),
                        children=[
                            text(stat.subject if is_bird else "All birds", text_sz, tw),
                            text(stat.headline, head_sz, tw, color),
                            text(stat.detail, text_sz, tw),
                        ],
                    ),
                ],
            )

        title = text(f"{day.date:%A, %B} {day.date.day}", title_sz, w)
        children = [title, line()]
        used = _line_h(title_sz) + rule

        strip = None
        rarest = self._rarest(day, birds)
        if rarest:
            label, name = rarest
            strip_h = _line_h(label_sz) + _line_h(text_sz) + gap
            tw = w - strip_h - 2 * gap
            strip = Box(
                style=Style(width=w, height=strip_h, flex_direction="row", gap=2 * gap, align_items="end"),
                children=[
                    picture(_art(name, assets_dir), strip_h, strip_h - gap // 2),
                    Box(style=Style(width=tw, height=strip_h - gap // 2, flex_direction="column"),
                        children=[text(_caps(label), label_sz, tw), text(name, text_sz, tw)]),
                ],
            )
            used += rule + strip_h

        if day.stats:
            row_h = (h - used) // len(day.stats)
            children += [stat_row(s, row_h) for s in day.stats]
        else:
            empty_h = h - used
            children.append(Box(
                style=Style(width=w, height=empty_h, align_items="center"),
                children=[text("No birds heard yet", head_sz, w, align="center")]))
        if strip:
            children += [line(), strip]

        root = Box(
            style=Style(width=width, height=height, background=_BG,
                        padding=(pad_y, pad_x, pad_y, pad_x), flex_direction="column"),
            children=children,
        )
        return render(root, width, height, background=_BG)
