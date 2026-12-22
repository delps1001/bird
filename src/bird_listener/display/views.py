"""The views the frame can show, by name.

``--renderer`` and the schedule file both pick from here. To add a view, add its
name to ``VIEW_NAMES`` and build it in :func:`create_view`.
"""
from __future__ import annotations

from bird_listener.config import Config
from bird_listener.ports import DetectionRepository, DisplayRenderer

VIEW_NAMES = (
    "pillow",
    "grid",
    "picolay",
    "magazine",
    "scoreboard",
    "fieldguide",
    "filmstrip",
    "tower",
    "focus",
    "stats",
)


def create_view(
    name: str,
    config: Config,
    repository: DetectionRepository,
    qr_base_url: str | None = None,
) -> DisplayRenderer:
    """Build one view. ``repository`` is for views that need more than the ranked birds."""
    # Imported here so that a view's dependencies load only when it is used.
    inset = config.boundary_inset
    if name == "pillow":
        from bird_listener.display.renderer import PillowRenderer
        return PillowRenderer()
    if name == "grid":
        from bird_listener.display.grid_layout import GridDisplayLayout
        from bird_listener.display.grid_renderer import GridRenderer
        return GridRenderer(layout=GridDisplayLayout(inset=inset))
    if name == "picolay":
        from bird_listener.display.grid_layout import GridDisplayLayout
        from bird_listener.display.grid_renderer_picolay import PicolayGridRenderer
        return PicolayGridRenderer(layout=GridDisplayLayout(inset=inset))
    if name == "magazine":
        from bird_listener.display.magazine_renderer import MagazineRenderer
        return MagazineRenderer(inset=inset)
    if name == "scoreboard":
        from bird_listener.display.scoreboard_renderer import ScoreboardRenderer
        return ScoreboardRenderer(inset=inset)
    if name == "fieldguide":
        from bird_listener.display.fieldguide_renderer import FieldGuideRenderer
        return FieldGuideRenderer(inset=inset)
    if name == "filmstrip":
        from bird_listener.display.filmstrip_renderer import FilmstripRenderer
        return FilmstripRenderer(inset=inset)
    if name == "tower":
        from bird_listener.display.tower_renderer import TowerRenderer
        return TowerRenderer(inset=inset)
    if name == "focus":
        from bird_listener.display.focus_renderer import FocusRenderer
        return FocusRenderer(inset=inset, qr_base_url=qr_base_url)
    if name == "stats":
        if not hasattr(repository, "get_heard"):
            raise ValueError("the stats view needs a BirdNET-Go database (--birdnetgo-db)")
        from bird_listener.display.stats_renderer import StatsRenderer
        return StatsRenderer(repository, inset=inset)
    raise ValueError(f"unknown view {name!r}; choose from {', '.join(VIEW_NAMES)}")
