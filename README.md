# CS2 Demo Analyzer

Offline analyzer for Counter-Strike 2 `.dem` demo files. It produces per-player statistics and a 2D radar replay from a demo on disk.

[![Tests](https://github.com/csiqteam-dotcom/cs2-demo-analyzer/actions/workflows/tests.yml/badge.svg)](https://github.com/csiqteam-dotcom/cs2-demo-analyzer/actions/workflows/tests.yml)

## Features

- **Stats tab (GUI):** sortable per-player table with K, D, A, K/D, ADR, HS%, Util DMG, Flash Asst, Open K, Open D, Multi-K and Rounds. A round filter scopes the table and selecting a player shows their round-by-round detail (K, D, damage per round).
- **2D Replay tab (GUI):** a `QGraphicsView` radar with team-colored player dots, name/health tooltips, fading movement trails, kill markers, and smoke / HE / flash / fire / decoy circles. Includes a timeline slider, play/pause, 0.5x-4x speed, round selector, wheel zoom and right/middle-drag panning.
- **CLI:** the same stats table printed in a terminal, optionally restricted to specific rounds.
- **Offline and local-first:** parsing is done by `demoparser2==0.42.2`. No game memory access, no network calls at runtime, and HLAE is deliberately not used. Demos recorded on any machine work without a running game or external service.

> **Ethical scope:** this is a local review tool for demos you are entitled to analyze. It does not instrument the game, read game memory, or provide any in-game advantage.

`pandas` handles tabular data, PySide6 provides the GUI, and `matplotlib` is a declared dependency reserved for future graphs (it is not currently used).

## Quick start (Windows PowerShell)

```powershell
git clone https://github.com/csiqteam-dotcom/cs2-demo-analyzer.git
cd cs2-demo-analyzer
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

Launch the GUI, or print stats for a demo from the command line:

```powershell
python -m cs2_analyzer
python -m cs2_analyzer.cli path\to\demo.dem
```

Installing the package also provides the console scripts `cs2-analyzer` (GUI) and `cs2-analyzer-cli` (CLI).

### macOS / Linux

```bash
git clone https://github.com/csiqteam-dotcom/cs2-demo-analyzer.git
cd cs2-demo-analyzer
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m cs2_analyzer
python -m cs2_analyzer.cli demos/x.dem
```

## Usage

Put your `.dem` files in `demos/` (the folder is tracked with `demos/.gitkeep`; demo files themselves are git-ignored).

**GUI** - run `python -m cs2_analyzer`. Drag a `.dem` file onto the window or use **File > Open demo...** (`Ctrl+O`). Parsing runs in a background thread and both tabs become available when it finishes.

- **Stats:** choose *All rounds* or a specific round from the **Round** dropdown, click any column header to sort, and click a player row to see their per-round detail table.
- **2D Replay:** use the round selector and timeline slider to scrub, press the play button or **Space** to play/pause, press **1 / 2 / 3 / 4** for 0.5x / 1x / 2x / 4x speed, scroll to zoom, and right- or middle-drag to pan. Hover a dot for the player name, team and health.

**CLI** - run `python -m cs2_analyzer.cli demos/x.dem`, or limit metrics to selected rounds:

```powershell
python -m cs2_analyzer.cli demos/x.dem --rounds 1 2 3
```

## Project structure

```text
cs2-demo-analyzer/
├── cs2_analyzer/
│   ├── assets/maps/
│   │   ├── radars/          # 13 bundled Valve radar PNGs (1024x1024)
│   │   └── overviews/       # 10 bundled Valve overview .txt configs
│   ├── __main__.py         # python -m cs2_analyzer entry point
│   ├── cli.py              # argparse CLI and text table output
│   ├── maps.py             # map names, calibration and world-to-pixel transform
│   ├── metrics.py          # per-player statistic computation
│   ├── parser.py           # event normalization, rounds, position sampling
│   ├── radar_widget.py     # QGraphicsView 2D replay widget
│   └── ui.py               # main window, tabs, threading and controls
├── demos/                 # local .dem files go here (ignored by git)
├── tests/                 # pytest suite
├── .github/
│   ├── ISSUE_TEMPLATE/     # bug report and feature request templates
│   ├── workflows/tests.yml # CI on Windows and Ubuntu
│   └── PULL_REQUEST_TEMPLATE.md
├── CONTRIBUTING.md
├── LICENSE                # MIT
├── NOTICE.md              # third-party code and bundled game assets
├── pyproject.toml
└── README.md
```

## How it works

1. **Parsing and rounds** (`parser.py`) - `demoparser2` reads death, damage, blind and utility events plus player positions. Events are normalized into consistent columns. Round boundaries come from `round_freeze_end` events (falling back to `round_start`), with warmup rounds excluded via `is_warmup_period` / `total_rounds_played`. Position samples are taken every 8th tick and capped at 6000 samples to bound memory use.
2. **Metrics** (`metrics.py`) - K/D/A, headshot percentage, ADR (damage divided by rounds), utility damage, flash assists, opening kills/deaths (first kill of each round) and multi-kills (rounds with two or more kills) are computed from the normalized events for the selected rounds.
3. **Radar mapping** (`maps.py`, `radar_widget.py`) - world coordinates are mapped onto the 1024x1024 radar images with:

   ```text
   px = (x - pos_x) / scale
   py = (pos_y - y) / scale
   ```

   `scale` is world units per pixel and the Y axis is flipped because images use a top-left origin while the game world's Y grows upward. The formula follows [awpy's `world_to_pixel`](https://github.com/pnxenopoulos/awpy) and the [CS2 demo analysis kit](https://github.com/Starfie1d1272/cs2-demo-analysis-kit); calibration values come from the Valve overview configs in the [SteamDatabase GameTracking-CSGO](https://github.com/SteamDatabase/GameTracking-CSGO) repository. The `*_lower` radars for Nuke, Vertigo and Train reuse their parent map's calibration.

The analyzer was validated against a real 424 MB `de_dust2` demo (28 rounds, 10 players, 6000 replay frames).

## Testing

```powershell
python -m pytest -q
```

All 34 tests pass locally. CI runs the same command on **Windows** and **Ubuntu** with Python 3.12 (plus an Ubuntu Python 3.10 job).

## Troubleshooting

- **PySide6 platform plugin errors on Linux** (e.g. `Could not load the Qt platform plugin "xcb"`): install the system Qt/xcb dependencies, or set `QT_QPA_PLATFORM=offscreen` for headless environments. Running the GUI requires a desktop session.
- **Unsupported map:** if no calibration or radar image exists, the replay falls back to auto-fitting world coordinates on a plain background and shows a warning banner; statistics still work.
- **Parse failures on corrupted or truncated demos:** the CLI prints the warning or error; the GUI shows a dialog with the details and lists any non-fatal warnings in the status bar's **Warnings (n)** button. Try re-downloading or re-recording the demo.
- **Closing during a large parse:** the window waits for the background parse thread to finish before exiting (a "Finishing parse before closing..." message is shown). Large demos can take a while; the progress bar stays active during parsing.

## Assets and legal notice

The bundled radar PNGs and Valve overview configs are **Valve-owned game assets**, included in this public repository for local, non-commercial visualization with attribution. They remain the property of their respective rights holders. See [NOTICE.md](NOTICE.md) for the full list, sources and third-party license information.

## Roadmap

- Position and utility heatmaps.
- Economy graphs per team and per round.
- Deeper utility analysis (flash blinds, smoke coverage, grenade trajectories).

## Contributing

Contributions are welcome - see [CONTRIBUTING.md](CONTRIBUTING.md) for setup, code style, map calibration guidance and the PR process.

## License

This project is released under the [MIT License](LICENSE). Third-party code and bundled game assets are covered by [NOTICE.md](NOTICE.md).