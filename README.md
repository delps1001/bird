# Bird Listener

A Raspberry Pi application that identifies birds by sound and displays recent detections on an e-ink screen. It captures audio from a microphone, runs it through [BirdNET](https://github.com/kahst/BirdNET-Analyzer) for species identification, and renders a ranked summary to a Waveshare 7.5" e-ink display.

It can also operate in **display-only mode**, reading detections from a [BirdNET-Pi](https://github.com/mcguirepr89/BirdNET-Pi) database instead of capturing its own audio.

## Requirements

- Python 3.11 - 3.13
- [uv](https://docs.astral.sh/uv/) (recommended) or pip
- A microphone (for capture mode) or a BirdNET-Pi `birds.db` file (for display-only mode)
- Waveshare 7.5" V2 e-ink display (on Raspberry Pi) — on other platforms, output is saved as PNG files

## Installation

```bash
git clone <repo-url> && cd bird-listener
uv sync
```

## Usage

### Capture mode (microphone + analysis)

Captures audio, identifies birds with BirdNET, stores detections in a local SQLite database, and renders the display.

```bash
# Basic usage with default location
python main.py --lat 35.88 --lon -78.72

# Custom confidence threshold and refresh interval
python main.py --lat 35.88 --lon -78.72 --min-conf 0.90 --interval 60

# Single cycle (capture, analyze, render, then exit)
python main.py --lat 35.88 --lon -78.72 --once

# Use fake audio source for development/testing
python main.py --fake-audio --once
```

### Display-only mode (BirdNET-Pi database)

Reads detections from a BirdNET-Pi `birds.db` file (e.g. copied via rsync from another Pi) and renders the display. No microphone or analysis needed.

```bash
# Read from a rsync'd BirdNET-Pi database
python main.py --birdnetpi-db /mnt/birdnet/birds.db

# With custom refresh interval
python main.py --birdnetpi-db /path/to/birds.db --interval 60

# Single render then exit
python main.py --birdnetpi-db /path/to/birds.db --once
```

### Display-only mode (BirdNET-Go database)

Reads a BirdNET-Go SQLite database (copied over by `scripts/sync-birdnetgo-db.sh`). Works with BirdNET v2.4 and BirdNET+ v3.0 detections, alone or mixed.

```bash
python main.py --birdnetgo-db birdnet.db --renderer focus
```

The `stats` view shows the day's most unusual stats ("most since August 16", "first since September 29"), with the rarest bird in a small strip. Before noon it sums up the previous day. It needs a BirdNET-Go database. To list the stats for past days:

```bash
uv run python scripts/daily_stats.py birdnet.db --days 14
```

`assets/birdnet_species.tsv` maps every scientific name those models use to one common name, so renamed birds keep their art and totals. Non-birds and detections marked as false positives in BirdNET-Go are not shown. Rebuild the table with `scripts/build_species_table.py` when a model or BirdNET-Go's taxonomy changes. It is derived from the BirdNET label files, [OpenFauna](https://github.com/tphakala/openfauna) (CC BY-SA 4.0) and BirdNET-Go's genus taxonomy (eBird/Clements, Cornell Lab of Ornithology, non-commercial use; GBIF).

### Switching between views

`--schedule` replaces `--renderer` with a file of rules, so the frame can show different views at different hours, rotate through several on an interval, or both. [`views.example.toml`](views.example.toml) is a starting point.

```toml
[[show]]                          # after dark: one view
views = ["scoreboard"]
from = "sunset"
to = "sunrise"

[[show]]                          # the rest of the day: take turns
views = ["focus", "fieldguide"]
every = "30m"
```

```bash
python main.py --birdnetgo-db birdnet.db --schedule views.toml
```

- `views` takes any `--renderer` names. With two or more, `every` sets how often to move to the next (minutes or hours: `"30m"`, `"2h"`). Waveshare advises at least 3 minutes between refreshes of the panel.
- `from` and `to` are 24-hour local times such as `"18:00"`, or `"sunrise"` and `"sunset"`, which follow the seasons at `--lat`/`--lon`. They can run past midnight. If `sunset` to `"20:00"` has nothing left on a day when the sun sets later, the rule is skipped that day.
- The first rule whose hours include the current time wins. The last rule must have no hours, so there is always a view to show.
- The switch happens on the first refresh after the set time, so up to `--interval` seconds late. Restart the service after editing the file.

### CLI options

| Flag | Default | Description |
|---|---|---|
| `--lat` | `35.88` | Latitude for BirdNET location filter and sunrise/sunset |
| `--lon` | `-78.72` | Longitude for BirdNET location filter and sunrise/sunset |
| `--min-conf` | `0.85` | Minimum confidence threshold (0-1) |
| `--db` | `detections.db` | Path to local detections database |
| `--birdnetpi-db` | — | Path to BirdNET-Pi `birds.db` (enables display-only mode) |
| `--renderer` | `grid` | Display layout (`grid`, `tower`, `focus`, ...). `focus` shows only the single rarest bird |
| `--schedule` | — | TOML file that switches views by time of day or on an interval; replaces `--renderer` |
| `--output` | `output` | Directory for rendered display images |
| `--assets` | `assets/birds` | Directory containing bird images |
| `--width` | `800` | Display width in pixels |
| `--height` | `480` | Display height in pixels |
| `--interval` | `30` | Seconds between refresh cycles |
| `--duration` | `15` | Audio capture duration in seconds |
| `--overlap` | `3` | Seconds of overlap between audio chunks |
| `--analyzer` | `birdnet-analyzer` | BirdNET backend (`birdnet-analyzer` or `birdnetlib`) |
| `--fake-audio` | — | Use fake audio source for testing |
| `--once` | — | Run one cycle then exit |

## Development

```bash
# Install with dev dependencies
uv sync --extra dev

# Run tests
uv run pytest

# Run tests with verbose output
uv run pytest -v
```

## Architecture

```
src/bird_listener/
├── audio/              # Microphone capture (and fake source for testing)
├── analysis/           # BirdNET analyzer wrappers
├── persistence/        # Detection storage (local SQLite + BirdNET-Pi read-only)
├── ranking/            # Species ranking by rarity and confidence
├── display/            # Rendering and display drivers (e-ink + file output)
├── config.py           # Application configuration
├── schedule.py         # Which view to show when
├── sun.py              # Sunrise and sunset for a location
├── orchestrator.py     # Main loop (capture mode + display-only mode)
└── ports.py            # Protocol interfaces
```

The application uses a ports-and-adapters architecture. Core interfaces are defined as Python `Protocol` classes in `ports.py`, with concrete implementations swapped in at the entry point (`main.py`).
