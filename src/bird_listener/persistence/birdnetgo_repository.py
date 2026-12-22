from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from bird_listener.persistence.models import Detection
from bird_listener.stats.finder import Heard

# Built by scripts/build_species_table.py from BirdNET v2.4 and BirdNET+ v3.0.
_DEFAULT_SPECIES = Path(__file__).resolve().parents[3] / "assets" / "birdnet_species.tsv"


class Species(NamedTuple):
    common_name: str
    is_bird: bool


def load_species(species_file: Path) -> dict[str, Species]:
    """Parse ``scientific<TAB>common<TAB>1|0`` lines, keyed by scientific name.

    Old and new scientific names of one bird share a common name.
    """
    species: dict[str, Species] = {}
    with open(species_file, encoding="utf-8") as f:
        for line in f:
            scientific, common, bird = line.rstrip("\n").split("\t")
            species[scientific] = Species(common, bird == "1")
    return species


# BirdNET-Go stores UTC epoch seconds; Detection.detected_at is naive *local* time
# everywhere else in the app, so convert on read.
class BirdNetGoRepository:
    """Read-only repository that queries BirdNET-Go's normalized v2 schema.

    BirdNET-Go's ``labels`` table stores only ``scientific_name``, and that name
    depends on the model and BirdNET-Go version that made the detection. Results
    are therefore merged by common name. Non-birds (BirdNET+ v3.0 also detects
    frogs, insects, mammals and noises) and detections reviewed as false
    positives are left out.
    """

    def __init__(
        self,
        db_path: Path,
        min_confidence: float = 0.0,
        species_file: Path = _DEFAULT_SPECIES,
    ) -> None:
        self._uri = f"file:{db_path}?mode=ro"
        self._min_confidence = min_confidence
        self._species = load_species(species_file)

    def _common_name(self, scientific_name: str) -> str | None:
        """Common name of a bird, or None for a non-bird.

        A species missing from the table is shown under its scientific name.
        """
        species = self._species.get(scientific_name)
        if species is None:
            return scientific_name
        return species.common_name if species.is_bird else None

    def _query(
        self, columns: str, suffix: str = "", since_ts: int = 0
    ) -> list[tuple[str, tuple]]:
        """Return (common name, row) for bird detections; row[0] is the scientific name."""
        conn = sqlite3.connect(self._uri, uri=True)
        try:
            # Databases made by scripts/migrate_to_birdnetgo.py have no reviews.
            has_reviews = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'detection_reviews'"
            ).fetchone()
            not_rejected = (
                "AND d.id NOT IN (SELECT detection_id FROM detection_reviews "
                "WHERE verified = 'false_positive') "
                if has_reviews
                else ""
            )
            rows = conn.execute(
                f"SELECT {columns} "
                "FROM detections d "
                "JOIN labels l ON d.label_id = l.id "
                "JOIN label_types t ON l.label_type_id = t.id "
                "WHERE d.detected_at >= ? AND d.confidence >= ? AND t.name = 'species' "
                f"{not_rejected}{suffix}",
                (since_ts, self._min_confidence),
            ).fetchall()
        finally:
            conn.close()
        named = ((self._common_name(row[0]), row) for row in rows)
        return [(name, row) for name, row in named if name is not None]

    def record_detection(self, detection: Detection) -> None:
        raise NotImplementedError("BirdNET-Go repository is read-only")

    def get_detections_since(self, since: datetime) -> list[Detection]:
        rows = self._query(
            "l.scientific_name, d.confidence, d.detected_at, d.id",
            "ORDER BY d.detected_at DESC",
            since_ts=int(since.timestamp()),  # naive `since` is local time
        )
        return [
            Detection(
                common_name=name,
                scientific_name=row[0],
                confidence=row[1],
                detected_at=datetime.fromtimestamp(row[2]),
                id=row[3],
            )
            for name, row in rows
        ]

    def get_lifetime_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for name, (_, count) in self._query(
            "l.scientific_name, COUNT(*)", "GROUP BY l.scientific_name"
        ):
            counts[name] = counts.get(name, 0) + count
        return counts

    def get_lifetime_unique_days(self) -> dict[str, int]:
        # Collect the days themselves: two names for one bird can share a day.
        days: dict[str, set[str]] = {}
        for name, (_, day) in self._query(
            "DISTINCT l.scientific_name, date(d.detected_at, 'unixepoch', 'localtime')"
        ):
            days.setdefault(name, set()).add(day)
        return {name: len(d) for name, d in days.items()}

    def get_first_detection_times(self) -> dict[str, datetime]:
        firsts: dict[str, int] = {}
        for name, (_, first) in self._query(
            "l.scientific_name, MIN(d.detected_at)", "GROUP BY l.scientific_name"
        ):
            firsts[name] = min(first, firsts.get(name, first))
        return {name: datetime.fromtimestamp(ts) for name, ts in firsts.items()}

    def get_heard(self) -> list[Heard]:
        """All bird detections with the model that made them, for the daily stats."""
        return [
            Heard(name, model_id, datetime.fromtimestamp(ts))
            for name, (_, model_id, ts) in self._query(
                "l.scientific_name, d.model_id, d.detected_at"
            )
        ]
