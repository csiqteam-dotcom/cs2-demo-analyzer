"""Tests for the offline map/radar asset module (no network required)."""

import importlib.util
from pathlib import Path

import pytest

_MODULE_PATH = Path(__file__).resolve().parents[1] / "cs2_analyzer" / "maps.py"
_SPEC = importlib.util.spec_from_file_location("cs2_analyzer_maps", _MODULE_PATH)
maps = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(maps)

CALIBRATIONS = maps.CALIBRATIONS
MapCalibration = maps.MapCalibration
get_calibration = maps.get_calibration
normalize_map_name = maps.normalize_map_name
radar_available = maps.radar_available
radar_path = maps.radar_path
world_to_pixel = maps.world_to_pixel


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("de_ancient", "de_ancient"),
        ("  DE_ANCIENT  ", "de_ancient"),
        ('"de_mirage"', "de_mirage"),
        ("'de_dust2'", "de_dust2"),
        ("workshop/de_ancient", "de_ancient"),
        ("maps/de_mirage.dem", "de_mirage"),
        ("de_dust2.bsp", "de_dust2"),
        ("ancient", "de_ancient"),
        ("mirage", "de_mirage"),
        ("nuke_lower", "de_nuke_lower"),
        ("de_nuke_lower", "de_nuke_lower"),
        ("unknown_map", "unknown_map"),
        ("", ""),
    ],
)
def test_normalize_map_name(raw, expected):
    assert normalize_map_name(raw) == expected


def test_calibrations_have_expected_values():
    ancient = CALIBRATIONS["de_ancient"]
    assert ancient == MapCalibration(
        name="de_ancient", pos_x=-2953.0, pos_y=2164.0, scale=5.0, radar_file="de_ancient.png"
    )
    assert CALIBRATIONS["de_mirage"].pos_x == -3230.0
    assert CALIBRATIONS["de_mirage"].pos_y == 1713.0
    assert CALIBRATIONS["de_mirage"].scale == 5.0
    assert CALIBRATIONS["de_dust2"].scale == 4.4


def test_calibration_aliases_share_objects():
    assert CALIBRATIONS["ancient"] is CALIBRATIONS["de_ancient"]
    assert CALIBRATIONS["dust2"] is CALIBRATIONS["de_dust2"]
    assert CALIBRATIONS["nuke_lower"] is CALIBRATIONS["de_nuke_lower"]


@pytest.mark.parametrize(
    ("query", "name"),
    [
        ("de_ancient", "de_ancient"),
        ("ancient", "de_ancient"),
        ('"de_mirage"', "de_mirage"),
        ("maps/de_dust2.dem", "de_dust2"),
        ("de_nuke_lower", "de_nuke_lower"),
        ("nuke_lower", "de_nuke_lower"),
        ("workshop/de_inferno.bsp", "de_inferno"),
    ],
)
def test_get_calibration(query, name):
    cal = get_calibration(query)
    assert cal is not None
    assert cal.name == name


def test_get_calibration_unknown():
    assert get_calibration("de_no_such_map") is None


def test_world_to_pixel_ancient_exact():
    cal = get_calibration("de_ancient")
    assert world_to_pixel(0.0, 0.0, cal) == (590.6, 432.8)
    assert world_to_pixel(cal.pos_x, cal.pos_y, cal) == (0.0, 0.0)


def test_world_to_pixel_mirage_exact():
    cal = get_calibration("de_mirage")
    assert world_to_pixel(0.0, 0.0, cal) == (646.0, 342.6)
    assert world_to_pixel(-3230.0, 1713.0, cal) == (0.0, 0.0)


def test_world_to_pixel_y_axis_is_flipped():
    cal = get_calibration("de_ancient")
    px1, py1 = world_to_pixel(0.0, 1000.0, cal)
    px2, py2 = world_to_pixel(0.0, 0.0, cal)
    assert px1 == px2
    assert py1 < py2


def test_radar_path_and_availability():
    cal = get_calibration("de_ancient")
    path = radar_path(cal)
    assert path.is_absolute()
    assert path.name == "de_ancient.png"
    assert path.parts[-4:-1] == ("assets", "maps", "radars")
    assert radar_available(cal) is True


def test_radar_path_for_missing_png():
    cal = MapCalibration("de_nowhere", 0.0, 0.0, 1.0, "de_nowhere.png")
    assert radar_path(cal).name == "de_nowhere.png"
    assert radar_available(cal) is False

