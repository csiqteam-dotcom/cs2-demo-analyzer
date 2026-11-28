# NOTICE

This file lists third-party software and game assets used by CS2 Demo Analyzer. It is provided for attribution only; it does not claim rights we do not own.

## Bundled Valve game assets

This repository **bundles** Valve-owned Counter-Strike game assets. They remain the property of Valve Corporation and/or its licensors. We include them solely for local, non-commercial visualization of demos inside this tool, with attribution as described below. We do not claim authorship of, or any license to, these assets. If you are a rights holder and object to their inclusion, please open an issue in this repository and we will remove them.

### Radar images

`cs2_analyzer/assets/maps/radars/` contains 13 PNG images (1024x1024) for:

`de_ancient`, `de_mirage`, `de_dust2`, `de_inferno`, `de_nuke`, `de_vertigo`, `de_train`, `de_overpass`, `de_anubis`, `de_cache`, plus `_lower` variants for `de_nuke`, `de_vertigo` and `de_train`.

Source: the [CS2 demo analysis kit](https://github.com/Starfie1d1272/cs2-demo-analysis-kit), from which these Valve-owned images were obtained for offline use.

### Valve overview configs

`cs2_analyzer/assets/maps/overviews/` contains 10 Valve overview `.txt` files for `de_ancient`, `de_mirage`, `de_dust2`, `de_inferno`, `de_nuke`, `de_vertigo`, `de_train`, `de_overpass`, `de_anubis` and `de_cache`. They provide the `pos_x`, `pos_y` and `scale` calibration values used by `maps.py`.

Source: [SteamDatabase GameTracking-CSGO](https://github.com/SteamDatabase/GameTracking-CSGO), `game/csgo/pak01_dir/resource/overviews`. No separate overview file exists for the `_lower` variants; those reuse their parent map's calibration.

## Coordinate formula acknowledgments

The world-to-pixel conversion used for the radar (`px = (x - pos_x) / scale`, `py = (pos_y - y) / scale`) follows:

- [awpy `world_to_pixel`](https://github.com/pnxenopoulos/awpy)
- [CS2 demo analysis kit `worldToRadar` calibration](https://github.com/Starfie1d1272/cs2-demo-analysis-kit)

## Third-party Python packages

- [demoparser2](https://pypi.org/project/demoparser2/) 0.42.2 - demo parsing; published from [LaihoE/demoparser](https://github.com/LaihoE/demoparser) under the **MIT License**.
- [PySide6](https://doc.qt.io/qtforpython/) - GUI toolkit; distributed by Qt under the **LGPL v3** or a commercial license.
- [pandas](https://pandas.pydata.org/) - tabular data handling; **BSD 3-Clause License**.
- [numpy](https://numpy.org/) - numerical arrays; **BSD 3-Clause License**.
- [matplotlib](https://matplotlib.org/) - declared dependency reserved for future graphs (not currently used); **Matplotlib License** (PSF-based).
- [pytest](https://pytest.org/) - development/test dependency; **MIT License**.

The MIT License in [LICENSE](LICENSE) applies to the original source code of this project only, not to the third-party packages or Valve-owned assets listed above.