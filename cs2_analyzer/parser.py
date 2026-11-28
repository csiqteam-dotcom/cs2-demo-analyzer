from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from demoparser2 import DemoParser

WARMUP_OTHER = ["is_warmup_period", "total_rounds_played"]
POSITION_PROPS = ["X", "Y", "Z", "health", "team_name", "total_rounds_played"]
SAMPLE_STEP = 8
MAX_SAMPLED_TICKS = 6000

KILLS_COLUMNS = [
    "tick", "round", "attacker_name", "attacker_steamid", "victim_name",
    "victim_steamid", "assister_name", "headshot", "assistedflash", "weapon",
    "distance", "dmg_health", "hitgroup", "attacker_team", "victim_team",
]
DAMAGE_COLUMNS = [
    "tick", "round", "attacker_name", "attacker_steamid", "victim_name",
    "victim_steamid", "dmg_health", "dmg_armor", "weapon", "hitgroup",
]
UTILITY_COLUMNS = ["tick", "round", "event_name", "x", "y", "z"]
BLIND_COLUMNS = ["tick", "round", "player_name", "player_steamid", "blind_duration"]
POSITION_COLUMNS = [
    "tick", "round", "steamid", "name", "team_name", "X", "Y", "Z", "health",
    "is_alive",
]
UTILITY_EVENTS = [
    ("hegrenade_detonate", "hegrenade_detonate"),
    ("smokegrenade_detonate", "smokegrenade_detonate"),
    ("flashbang_detonate", "flashbang_detonate"),
    ("decoy_detonate", "decoy_detonate"),
    ("inferno_startburn", "inferno_startburn"),
]


@dataclass
class ParsedDemo:
    path: Path
    map_name: str
    rounds: int
    kills: pd.DataFrame
    damage: pd.DataFrame
    utility: pd.DataFrame
    flash_blinds: pd.DataFrame
    round_bounds: dict[int, tuple[int, int]]
    players: list[str]
    positions: pd.DataFrame
    warnings: list[str] = field(default_factory=list)


def _empty(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame(columns=columns)


def _col(frame: pd.DataFrame, name: str, default=np.nan) -> pd.Series:
    if name in frame.columns:
        return frame[name]
    if isinstance(default, pd.Series):
        return default.reindex(frame.index)
    return pd.Series(default, index=frame.index)


def _coord(frame: pd.DataFrame, *names: str) -> pd.Series:
    for name in names:
        if name in frame.columns:
            return frame[name]
    return pd.Series(np.nan, index=frame.index)


def _competitive_mask(frame: pd.DataFrame) -> pd.Series:
    if "is_warmup_period" in frame.columns:
        warmup = frame["is_warmup_period"]
        if warmup.notna().any():
            return ~warmup.fillna(False).astype(bool)
    if "total_rounds_played" in frame.columns:
        played = pd.to_numeric(frame["total_rounds_played"], errors="coerce")
        return ~(played.fillna(1) <= 0)
    return pd.Series(True, index=frame.index)


def _safe_event(parser, name: str, warnings: list[str], **kwargs) -> pd.DataFrame:
    try:
        frame = parser.parse_event(name, **kwargs)
    except Exception as exc:
        warnings.append(f"Event {name!r} could not be parsed: {exc}")
        return pd.DataFrame()
    return frame if isinstance(frame, pd.DataFrame) else pd.DataFrame()


def _event_ticks(frame: pd.DataFrame) -> list[int]:
    if frame.empty or "tick" not in frame.columns:
        return []
    ticks = pd.to_numeric(frame.loc[_competitive_mask(frame), "tick"], errors="coerce")
    return sorted({int(value) for value in ticks.dropna()})


def _round_starts(parser, warnings: list[str]) -> list[int]:
    for name in ("round_freeze_end", "round_start"):
        frame = _safe_event(parser, name, warnings, other=WARMUP_OTHER)
        ticks = _event_ticks(frame)
        if not ticks:
            continue
        if len(ticks) > 1 and "total_rounds_played" in frame.columns:
            played = pd.to_numeric(frame["total_rounds_played"], errors="coerce").fillna(1)
            warmup_ticks = set(_event_ticks(frame.loc[played <= 0]))
            kept = [tick for tick in ticks if tick not in warmup_ticks]
            if kept:
                ticks = kept
        return ticks
    return []


def _round_bounds(starts: list[int], last_tick: int) -> dict[int, tuple[int, int]]:
    bounds: dict[int, tuple[int, int]] = {}
    for index, start in enumerate(starts):
        end = starts[index + 1] - 1 if index + 1 < len(starts) else last_tick
        bounds[index + 1] = (start, max(end, start))
    return bounds


def _assign_round(ticks: pd.Series, starts: list[int]) -> pd.Series:
    values = pd.to_numeric(ticks, errors="coerce")
    assigned = np.zeros(len(values), dtype="int64")
    if starts:
        valid = values.notna().to_numpy()
        if valid.any():
            assigned[valid] = np.searchsorted(
                np.asarray(starts, dtype="int64"), values.to_numpy()[valid], side="right"
            )
    return pd.Series(assigned, index=values.index)


def _finalize(frame: pd.DataFrame, columns: list[str], starts: list[int]) -> pd.DataFrame:
    for column in columns:
        if column not in frame.columns:
            frame[column] = np.nan
    frame = frame[columns].reset_index(drop=True)
    frame["round"] = _assign_round(frame["tick"], starts).to_numpy()
    if starts:
        frame = frame[frame["round"].between(1, len(starts))]
    return frame[columns].reset_index(drop=True)


def _map_name(parser, warnings: list[str]) -> str:
    try:
        header = parser.parse_header()
    except Exception as exc:
        warnings.append(f"Header could not be parsed: {exc}")
        return ""
    if not isinstance(header, dict):
        return ""
    name = str(header.get("map_name", "") or header.get("map", "") or "").strip().lower().replace("\\", "/")
    if name.startswith("workshop/"):
        name = name[len("workshop/"):]
    return name


def _player_names(*frames_and_columns) -> list[str]:
    names: set[str] = set()
    for frame, columns in frames_and_columns:
        if not isinstance(frame, pd.DataFrame):
            continue
        for column in columns:
            if column not in frame.columns:
                continue
            for value in frame[column].dropna():
                text = str(value).strip()
                if text and text.lower() != "nan":
                    names.add(text)
    return sorted(names)


def parse_demo(path: str | Path) -> ParsedDemo:
    path = Path(path)
    warnings: list[str] = []
    parser = DemoParser(str(path))
    map_name = _map_name(parser, warnings)

    deaths = _safe_event(
        parser, "player_death", warnings,
        player=["team_name"], other=WARMUP_OTHER,
    )
    hurts = _safe_event(
        parser, "player_hurt", warnings,
        player=["team_name"], other=WARMUP_OTHER,
    )
    blinds = _safe_event(
        parser, "player_blind", warnings,
        player=["team_name"], other=WARMUP_OTHER,
    )
    utility_frames: list[tuple[str, pd.DataFrame]] = []
    for event_name, label in UTILITY_EVENTS:
        frame = _safe_event(parser, event_name, warnings, other=WARMUP_OTHER)
        utility_frames.append((label, frame))

    starts = _round_starts(parser, warnings)
    all_ticks: list[int] = []
    for frame in (deaths, hurts, blinds) + tuple(item[1] for item in utility_frames):
        all_ticks.extend(_event_ticks(frame))
    all_ticks.extend(starts)
    if not starts:
        if all_ticks:
            starts = [min(all_ticks)]
            warnings.append("No round boundaries found; treating the demo as one round.")
        else:
            warnings.append("No rounds or ticks found in demo.")

    bounds = _round_bounds(starts, max(all_ticks) if all_ticks else 0)

    death_mask = _competitive_mask(deaths)
    kills_raw = pd.DataFrame({
        "tick": _col(deaths, "tick"),
        "round": np.nan,
        "attacker_name": _col(deaths, "attacker_name"),
        "attacker_steamid": _col(deaths, "attacker_steamid"),
        "victim_name": _col(deaths, "user_name"),
        "victim_steamid": _col(deaths, "user_steamid"),
        "assister_name": _col(deaths, "assister_name"),
        "headshot": _col(deaths, "headshot"),
        "assistedflash": _col(deaths, "assistedflash"),
        "weapon": _col(deaths, "weapon"),
        "distance": _col(deaths, "distance"),
        "dmg_health": _col(deaths, "dmg_health"),
        "hitgroup": _col(deaths, "hitgroup"),
        "attacker_team": _col(deaths, "attacker_team_name"),
        "victim_team": _col(deaths, "user_team_name"),
    }, index=deaths.index).loc[death_mask]
    kills = _finalize(kills_raw, KILLS_COLUMNS, starts)

    hurt_mask = _competitive_mask(hurts)
    damage_raw = pd.DataFrame({
        "tick": _col(hurts, "tick"),
        "round": np.nan,
        "attacker_name": _col(hurts, "attacker_name"),
        "attacker_steamid": _col(hurts, "attacker_steamid"),
        "victim_name": _col(hurts, "user_name"),
        "victim_steamid": _col(hurts, "user_steamid"),
        "dmg_health": _col(hurts, "dmg_health"),
        "dmg_armor": _col(hurts, "dmg_armor"),
        "weapon": _col(hurts, "weapon"),
        "hitgroup": _col(hurts, "hitgroup"),
    }, index=hurts.index).loc[hurt_mask]
    damage = _finalize(damage_raw, DAMAGE_COLUMNS, starts)

    utility_parts: list[pd.DataFrame] = []
    for label, frame in utility_frames:
        if frame.empty:
            continue
        utility_parts.append(pd.DataFrame({
            "tick": _col(frame, "tick"),
            "round": np.nan,
            "event_name": label,
            "x": _coord(frame, "x", "X"),
            "y": _coord(frame, "y", "Y"),
            "z": _coord(frame, "z", "Z"),
        }, index=frame.index).loc[_competitive_mask(frame)])
    utility = (
        _finalize(pd.concat(utility_parts, ignore_index=True), UTILITY_COLUMNS, starts)
        if utility_parts else _empty(UTILITY_COLUMNS)
    )

    blind_mask = _competitive_mask(blinds)
    blinds_raw = pd.DataFrame({
        "tick": _col(blinds, "tick"),
        "round": np.nan,
        "player_name": _col(blinds, "user_name"),
        "player_steamid": _col(blinds, "user_steamid"),
        "blind_duration": _col(blinds, "blind_duration", _col(blinds, "flash_duration")),
    }, index=blinds.index).loc[blind_mask]
    flash_blinds = _finalize(blinds_raw, BLIND_COLUMNS, starts)

    positions = _empty(POSITION_COLUMNS)
    if bounds:
        first_tick = bounds[1][0]
        last_tick = bounds[len(bounds)][1]
        sampled = list(range(first_tick, last_tick + 1, SAMPLE_STEP))
        if len(sampled) > MAX_SAMPLED_TICKS:
            indexes = np.unique(
                np.linspace(0, len(sampled) - 1, MAX_SAMPLED_TICKS).astype(int)
            )
            sampled = [sampled[int(index)] for index in indexes]
        try:
            position_frame = parser.parse_ticks(POSITION_PROPS, ticks=sampled)
        except Exception as exc:
            warnings.append(f"Ticks could not be parsed: {exc}")
            position_frame = pd.DataFrame()
        if not isinstance(position_frame, pd.DataFrame):
            position_frame = pd.DataFrame()
        if not position_frame.empty:
            for column in ("name", "steamid"):
                if column in position_frame.columns:
                    position_frame = position_frame[position_frame[column].notna()]
            if not position_frame.empty:
                position_raw = pd.DataFrame({
                    "tick": _col(position_frame, "tick"),
                    "round": np.nan,
                    "steamid": pd.to_numeric(_col(position_frame, "steamid"), errors="coerce"),
                    "name": _col(position_frame, "name"),
                    "team_name": _col(position_frame, "team_name"),
                    "X": _col(position_frame, "X"),
                    "Y": _col(position_frame, "Y"),
                    "Z": _col(position_frame, "Z"),
                    "health": _col(position_frame, "health"),
                }, index=position_frame.index)
                health = pd.to_numeric(position_raw["health"], errors="coerce").fillna(0)
                position_raw["is_alive"] = health > 0
                positions = _finalize(position_raw, POSITION_COLUMNS, starts)
                positions["steamid"] = pd.to_numeric(
                    positions["steamid"], errors="coerce"
                ).astype("int64")

    players = _player_names(
        (kills, ["attacker_name", "victim_name", "assister_name"]),
        (damage, ["attacker_name", "victim_name"]),
        (flash_blinds, ["player_name"]),
        (positions, ["name"]),
    )

    return ParsedDemo(
        path=path,
        map_name=map_name,
        rounds=len(bounds),
        kills=kills,
        damage=damage,
        utility=utility,
        flash_blinds=flash_blinds,
        round_bounds=bounds,
        players=players,
        positions=positions,
        warnings=warnings,
    )