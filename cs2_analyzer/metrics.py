from dataclasses import dataclass

import pandas as pd

from cs2_analyzer.parser import ParsedDemo

UTILITY_WEAPONS = {
    "hegrenade",
    "molotov",
    "incendiarygrenade",
    "flashbang",
    "smokegrenade",
    "decoy",
}
DATAFRAME_COLUMNS = [
    "Player", "K", "D", "A", "K/D", "ADR", "HS%", "Util DMG", "Flash Asst",
    "Open K", "Open D", "Multi-K", "Rounds",
]


@dataclass
class PlayerStats:
    name: str
    steamid: int | None = None
    kills: int = 0
    deaths: int = 0
    assists: int = 0
    kd: float = 0.0
    adr: float = 0.0
    hs_pct: float = 0.0
    utility_damage: int = 0
    flash_assists: int = 0
    opening_kills: int = 0
    opening_deaths: int = 0
    multi_kills: int = 0
    rounds: int = 0


def _is_true(value) -> bool:
    if value is None:
        return False
    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass
    if isinstance(value, (bool, int, float)):
        return bool(value)
    return str(value).strip().lower() in {"true", "1", "1.0", "yes"}


def _truthy(series: pd.Series) -> pd.Series:
    return series.map(_is_true).fillna(False).astype(bool)


def _series(frame: pd.DataFrame, column: str, default) -> pd.Series:
    if column in frame.columns:
        return frame[column]
    return pd.Series([default] * len(frame), index=frame.index)


def _is_utility(value) -> bool:
    return str(value or "").strip().lower() in UTILITY_WEAPONS


def _round_values(frame: pd.DataFrame) -> set[int]:
    if "round" not in frame.columns or frame.empty:
        return set()
    values = pd.to_numeric(frame["round"], errors="coerce").dropna()
    return {int(value) for value in values if value > 0}


def _player_names(*frames: pd.DataFrame) -> list[str]:
    names: set[str] = set()
    for frame in frames:
        for column in ("attacker_name", "victim_name", "assister_name"):
            if column not in frame.columns:
                continue
            for value in frame[column].dropna():
                text = str(value).strip()
                if text and text.lower() != "nan":
                    names.add(text)
    return sorted(names)


def _steam_ids(*frames: pd.DataFrame) -> dict[str, int]:
    found: dict[str, int] = {}
    for frame in frames:
        for name_col, id_col in (
            ("attacker_name", "attacker_steamid"),
            ("victim_name", "victim_steamid"),
        ):
            if name_col not in frame.columns or id_col not in frame.columns:
                continue
            for name, steamid in zip(frame[name_col], frame[id_col]):
                if pd.isna(name) or pd.isna(steamid) or name in found:
                    continue
                try:
                    found[str(name)] = int(steamid)
                except (TypeError, ValueError, OverflowError):
                    continue
    return found


def compute_player_stats(
    demo: ParsedDemo, rounds: list[int] | None = None
) -> list[PlayerStats]:
    kills = demo.kills
    damage = demo.damage
    if rounds is not None:
        wanted = {int(round_number) for round_number in rounds}
        kills = kills[kills["round"].isin(wanted)]
        damage = damage[damage["round"].isin(wanted)]
        considered = wanted
    else:
        considered = _round_values(kills) | _round_values(damage)
        if considered:
            kills = kills[kills["round"].isin(considered)]
            damage = damage[damage["round"].isin(considered)]

    round_count = len(considered)
    denominator = max(round_count, 1)

    kill_attacker = _series(kills, "attacker_name", None)
    kill_victim = _series(kills, "victim_name", None)
    kill_assister = _series(kills, "assister_name", None)
    headshot = _truthy(_series(kills, "headshot", False))
    assistedflash = _truthy(_series(kills, "assistedflash", False))

    damage_attacker = _series(damage, "attacker_name", None)
    damage_weapon = _series(damage, "weapon", "")
    damage_health = pd.to_numeric(
        _series(damage, "dmg_health", 0), errors="coerce"
    ).fillna(0)
    utility_mask = damage_weapon.map(_is_utility)

    names = _player_names(kills, damage)
    steam_ids = _steam_ids(kills, damage)

    first_kills = kills.iloc[0:0]
    if not kills.empty and "tick" in kills.columns and "round" in kills.columns:
        ordered = kills.assign(
            _sort_tick=pd.to_numeric(kills["tick"], errors="coerce").fillna(0)
        ).sort_values("_sort_tick", kind="mergesort")
        first_kills = ordered.drop_duplicates("round", keep="first")

    stats: list[PlayerStats] = []
    for name in names:
        killed_mask = kill_attacker == name
        died_mask = kill_victim == name
        assist_mask = kill_assister.notna() & (kill_assister == name)
        kill_count = int(killed_mask.sum())
        death_count = int(died_mask.sum())
        assist_count = int(assist_mask.sum())
        headshot_pct = float(headshot[killed_mask].mean() * 100) if kill_count else 0.0
        damage_total = float(damage_health[damage_attacker == name].sum())
        util_damage = int(
            damage_health[(damage_attacker == name) & utility_mask].sum()
        )
        flash_assists = int((assist_mask & assistedflash).sum())

        opening_kills = 0
        opening_deaths = 0
        if not first_kills.empty:
            opening_kills = int((first_kills["attacker_name"] == name).sum())
            opening_deaths = int((first_kills["victim_name"] == name).sum())

        multi_kills = 0
        if kill_count:
            per_round = kills.loc[killed_mask].groupby("round").size()
            multi_kills = int((per_round >= 2).sum())

        stats.append(PlayerStats(
            name=name,
            steamid=steam_ids.get(name),
            kills=kill_count,
            deaths=death_count,
            assists=assist_count,
            kd=kill_count / max(death_count, 1),
            adr=damage_total / denominator,
            hs_pct=headshot_pct,
            utility_damage=util_damage,
            flash_assists=flash_assists,
            opening_kills=opening_kills,
            opening_deaths=opening_deaths,
            multi_kills=multi_kills,
            rounds=round_count,
        ))

    return stats


def stats_to_dataframe(stats: list[PlayerStats]) -> pd.DataFrame:
    rows = [
        {
            "Player": player.name,
            "K": player.kills,
            "D": player.deaths,
            "A": player.assists,
            "K/D": round(player.kd, 2),
            "ADR": round(player.adr, 2),
            "HS%": round(player.hs_pct, 2),
            "Util DMG": player.utility_damage,
            "Flash Asst": player.flash_assists,
            "Open K": player.opening_kills,
            "Open D": player.opening_deaths,
            "Multi-K": player.multi_kills,
            "Rounds": player.rounds,
        }
        for player in stats
    ]
    return pd.DataFrame(rows, columns=DATAFRAME_COLUMNS)