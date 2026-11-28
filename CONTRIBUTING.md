# Contributing

Thanks for helping improve CS2 Demo Analyzer. This document covers local setup, coding conventions, map calibration work and the review process.

## Development setup

```powershell
git clone https://github.com/csiqteam-dotcom/cs2-demo-analyzer.git
cd cs2-demo-analyzer
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

On macOS/Linux use `source .venv/bin/activate`. Place demo files in `demos/`; they are git-ignored via `.gitignore`.

## Running tests

```powershell
python -m pytest -q
```

CI runs the same command on Windows and Ubuntu with Python 3.12 and on Ubuntu with Python 3.10. Please make sure the suite passes before opening a pull request, and add tests for new parsing, metric or mapping behavior.

## Code style

- Follow **PEP 8** and use type hints on new functions and methods.
- Keep responsibilities separated: `parser.py` normalizes demo events and rounds, `metrics.py` computes statistics, `maps.py` owns calibration, `radar_widget.py` renders the radar, `ui.py` owns windows and threading, and `cli.py` owns terminal output.
- Keep all work offline: do not add network calls, game-memory access or HLAE dependencies.
- Keep parsing bounded (position sampling is every 8th tick, capped at 6000) and avoid loading full demo tick data into memory.
- Document any new third-party asset or dependency in `NOTICE.md`.

## Adding a new map calibration or asset

1. Copy the Valve overview `.txt` for the map into `cs2_analyzer/assets/maps/overviews/` and record its source and status in `NOTICE.md`.
2. Add the 1024x1024 radar PNG to `cs2_analyzer/assets/maps/radars/`. These are Valve-owned assets; include only images you are entitled to use and note the source in `NOTICE.md`.
3. Add a `MapCalibration` entry in `cs2_analyzer/maps.py` with the map name, `pos_x`, `pos_y`, `scale` and radar filename from the overview. Add a short alias in `_SHORT_ALIASES` if the map is commonly referenced without the `de_` prefix.
4. Multi-level maps (`*_lower`) reuse their parent map's calibration; add a radar file and a separate calibration entry pointing at the same `pos_x`, `pos_y` and `scale` values.
5. Add or update tests in `tests/test_maps.py` for name normalization, calibration lookup and `world_to_pixel`.
6. Verify in the CLI and in the 2D Replay tab with a real demo; an unsupported map shows an auto-fit warning banner.

## Pull requests

- Fork the repository, work on a focused branch and keep changes minimal.
- Describe the change and link the related issue in the PR template; include the commands you ran and your OS/Python version.
- Confirm `python -m pytest -q` passes, update docs when behavior changes, and never commit `.dem` files, virtual environments or credentials.
- Be explicit about any new assets or licenses so the licensing note stays accurate.

## Reporting issues

Use the bug report or feature request template. For bugs, include your OS and Python version, the demo map and round count, exact reproduction steps, expected versus actual behavior, and any error output or screenshots. Do not upload demo files to a public issue unless specifically requested.