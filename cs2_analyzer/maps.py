"""Offline map/radar calibration for the CS2 demo analyzer.

The pixel conversion for the bundled 1024x1024 radar images is::

    px = (world_x - pos_x) / scale
    py = (pos_y - world_y) / scale

The Y axis is flipped because radar images use top-left origin while the
game world's Y axis grows upward.  ``scale`` is world units per pixel.

Formula sources:
  * awpy ``world_to_pixel``:
    https://raw.githubusercontent.com/pnxenopoulos/awpy/main/crates/awpy-python/python/awpy/plot.py
  * CS2 demo analysis kit ``worldToRadar``:
    https://raw.githubusercontent.com/Starfie1d1272/cs2-demo-analysis-kit/main/packages/maps/src/calibration.ts

Calibration values were parsed from the Valve overview files bundled in
``assets/maps/overviews`` (SteamDatabase GameTracking-CSGO repository):
https://github.com/SteamDatabase/GameTracking-CSGO/tree/master/game/csgo/pak01_dir/resource/overviews

The radar PNGs in ``assets/maps/radars`` are Valve-owned game assets,
downloaded from the CS2 demo analysis kit for offline use only.

The ``*_lower`` maps reuse the calibration of their parent map: the kit's
calibration data uses one overview transform per map and selects the upper
or lower radar image by player Z height.  No separate Valve overview file
exists for the lower-level variants.
"""

from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "MapCalibration",
    "CALIBRATIONS",
    "normalize_map_name",
    "get_calibration",
    "world_to_pixel",
    "radar_path",
    "radar_available",
]


@dataclass(frozen=True)
class MapCalibration:
    name: str
    pos_x: float
    pos_y: float
    scale: float
    radar_file: str


_RADARS_DIR = Path(__file__).resolve().parent / "assets" / "maps" / "radars"


def _make_calibration(
    name: str, pos_x: float, pos_y: float, scale: float, radar_file: str | None = None
) -> MapCalibration:
    return MapCalibration(
        name=name,
        pos_x=float(pos_x),
        pos_y=float(pos_y),
        scale=float(scale),
        radar_file=radar_file or f"{name}.png",
    )


_CANONICAL: dict[str, MapCalibration] = {
    "de_ancient": _make_calibration("de_ancient", -2953, 2164, 5),
    "de_mirage": _make_calibration("de_mirage", -3230, 1713, 5.0),
    "de_dust2": _make_calibration("de_dust2", -2476, 3239, 4.4),
    "de_inferno": _make_calibration("de_inferno", -2087, 3870, 4.9),
    "de_nuke": _make_calibration("de_nuke", -3453, 2887, 7),
    "de_vertigo": _make_calibration("de_vertigo", -3168, 1762, 4.0),
    "de_train": _make_calibration("de_train", -2308, 2078, 4.082077),
    "de_overpass": _make_calibration("de_overpass", -4831, 1781, 5.2),
    "de_anubis": _make_calibration("de_anubis", -2796, 3328, 5.22),
    "de_cache": _make_calibration("de_cache", -2000, 3250, 5.5),
    "de_nuke_lower": _make_calibration("de_nuke_lower", -3453, 2887, 7),
    "de_vertigo_lower": _make_calibration("de_vertigo_lower", -3168, 1762, 4.0),
    "de_train_lower": _make_calibration("de_train_lower", -2308, 2078, 4.082077),
}

_SHORT_ALIASES: dict[str, str] = {
    "ancient": "de_ancient",
    "mirage": "de_mirage",
    "dust2": "de_dust2",
    "inferno": "de_inferno",
    "nuke": "de_nuke",
    "vertigo": "de_vertigo",
    "train": "de_train",
    "overpass": "de_overpass",
    "anubis": "de_anubis",
    "cache": "de_cache",
    "nuke_lower": "de_nuke_lower",
    "vertigo_lower": "de_vertigo_lower",
    "train_lower": "de_train_lower",
}


def _build_calibrations() -> dict[str, MapCalibration]:
    table = dict(_CANONICAL)
    for alias, canonical in _SHORT_ALIASES.items():
        table[alias] = _CANONICAL[canonical]
    return table


CALIBRATIONS: dict[str, MapCalibration] = _build_calibrations()


def normalize_map_name(raw: str) -> str:
    """Lowercase, strip whitespace/quotes, strip 'workshop/' or 'maps/' prefixes, strip .dem/.bsp; map 'ancient' -> 'de_ancient'."""
    if raw is None:
        return ""
    name = str(raw).strip().strip('"\' ').strip().lower()
    name = name.replace("\\", "/")
    for prefix in ("workshop/", "maps/"):
        if name.startswith(prefix):
            name = name[len(prefix) :]
    for suffix in (".dem", ".bsp"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
    name = name.strip().strip("/")
    return _SHORT_ALIASES.get(name, name)


def get_calibration(map_name: str) -> MapCalibration | None:
    """Look up by canonical or alias; also tolerate strings like 'de_ancient_lower'."""
    return CALIBRATIONS.get(normalize_map_name(map_name))


def world_to_pixel(x: float, y: float, cal: MapCalibration) -> tuple[float, float]:
    """Return (px, py) on the 1024x1024 radar using (x-pos_x)/scale, (pos_y-y)/scale."""
    return ((x - cal.pos_x) / cal.scale, (cal.pos_y - y) / cal.scale)


def radar_path(cal: MapCalibration) -> Path:
    """Absolute path to the bundled PNG for this calibration."""
    return _RADARS_DIR / cal.radar_file


def radar_available(cal: MapCalibration) -> bool:
    """True if the PNG exists on disk."""
    return radar_path(cal).is_file()
