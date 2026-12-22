#!/usr/bin/env python3
"""Print the most unusual bird stats for past days, from a BirdNET-Go database.

    uv run python scripts/daily_stats.py birdnet.db --days 14
    uv run python scripts/daily_stats.py birdnet.db --date 2026-05-13 --all
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta
from pathlib import Path

from bird_listener.persistence.birdnetgo_repository import BirdNetGoRepository
from bird_listener.stats import day_facts, find_stats, pick_stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("db", type=Path)
    parser.add_argument("--date", type=date.fromisoformat, help="Last day to report (default: yesterday)")
    parser.add_argument("--days", type=int, default=1, help="Number of days to report")
    parser.add_argument("--until", type=time.fromisoformat, default=time.max, help="Clock time the day ends, e.g. 17:30")
    parser.add_argument("--min-conf", type=float, default=0.85)
    parser.add_argument("--limit", type=int, default=4)
    parser.add_argument("--all", action="store_true", help="Print every stat found, not only the picks")
    args = parser.parse_args()

    heard = BirdNetGoRepository(args.db, min_confidence=args.min_conf).get_heard()
    last = args.date or date.today() - timedelta(days=1)
    shown = []
    for back in reversed(range(args.days)):
        day = last - timedelta(days=back)
        print(f"\n{day:%a %b} {day.day}")
        if not any(h.at.date() == day for h in heard):
            print("  (nothing recorded)")
            shown = []
            continue
        as_of = datetime.combine(day, args.until)
        stats = find_stats(heard, as_of)
        picks = pick_stats(stats, args.limit, already_shown=shown)
        for stat in stats if args.all else picks:
            print(f"  {stat.score:4.1f}  {stat.text}")
        shown = picks
        # Top up a quiet day to three lines with plain facts.
        for fact in pick_stats(picks + day_facts(heard, as_of), 3)[len(picks):]:
            print(f"     -  {fact.text}")


if __name__ == "__main__":
    main()
