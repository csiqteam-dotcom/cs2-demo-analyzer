from pathlib import Path

import pandas as pd
import pytest

from cs2_analyzer.metrics import compute_player_stats, stats_to_dataframe
from cs2_analyzer.parser import ParsedDemo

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


def _kill(tick, round_number, attacker, victim, **kwargs):
    row = {column: None for column in KILLS_COLUMNS}
    row.update(
        tick=tick,
        round=round_number,
        attacker_name=attacker,
        victim_name=victim,
        assister_name=kwargs.get("assister"),
        headshot=kwargs.get("headshot", False),
        assistedflash=kwargs.get("assistedflash", False),
        weapon=kwargs.get("weapon", "ak47"),
        dmg_health=kwargs.get("dmg", 100),
        attacker_steamid=kwargs.get("attacker_steamid"),
        victim_steamid=kwargs.get("victim_steamid"),
    )
    return row


def _damage(tick, round_number, attacker, victim, amount, weapon="ak47"):
    row = {column: None for column in DAMAGE_COLUMNS}
    row.update(
        tick=tick,
        round=round_number,
        attacker_name=attacker,
        victim_name=victim,
        dmg_health=amount,
        weapon=weapon,
    )
    return row


@pytest.fixture
def demo():
    kills = pd.DataFrame([
        _kill(100, 1, "Alice", "Bob", headshot=True, assister="Carol",
              attacker_steamid=1, victim_steamid=2),
        _kill(150, 1, "Alice", "Dave",
              attacker_steamid=1, victim_steamid=4),
        _kill(200, 2, "Bob", "Alice", victim_steamid=1, attacker_steamid=2),
        _kill(210, 2, "Carol", "Eve", attacker_steamid=3),
        _kill(220, 2, "Carol", "Frank", attacker_steamid=3),
        _kill(300, 3, "Dave", "Carol", assister="Alice", assistedflash=True,
              attacker_steamid=4, victim_steamid=3),
    ], columns=KILLS_COLUMNS)
    damage = pd.DataFrame([
        _damage(90, 1, "Alice", "Bob", 50),
        _damage(100, 1, "Alice", "Bob", 50),
        _damage(150, 1, "Alice", "Dave", 100),
        _damage(200, 2, "Bob", "Alice", 100),
        _damage(215, 2, "Carol", "Eve", 40, weapon="hegrenade"),
        _damage(220, 2, "Carol", "Frank", 80),
        _damage(300, 3, "Dave", "Carol", 90),
    ], columns=DAMAGE_COLUMNS)
    return ParsedDemo(
        path=Path("sample.dem"),
        map_name="de_dust2",
        rounds=3,
        kills=kills,
        damage=damage,
        utility=pd.DataFrame(columns=UTILITY_COLUMNS),
        flash_blinds=pd.DataFrame(columns=BLIND_COLUMNS),
        round_bounds={1: (100, 199), 2: (200, 299), 3: (300, 399)},
        players=["Alice", "Bob", "Carol", "Dave", "Eve", "Frank"],
        positions=pd.DataFrame(columns=POSITION_COLUMNS),
    )


def _by_name(stats):
    return {player.name: player for player in stats}


def test_kills_deaths_assists_and_kd(demo):
    stats = _by_name(compute_player_stats(demo))
    assert stats["Alice"].kills == 2
    assert stats["Alice"].deaths == 1
    assert stats["Alice"].assists == 1
    assert stats["Alice"].kd == pytest.approx(2.0)
    assert stats["Carol"].kills == 2
    assert stats["Carol"].deaths == 1
    assert stats["Carol"].assists == 1
    assert stats["Bob"].kills == 1
    assert stats["Bob"].deaths == 1
    assert stats["Eve"].deaths == 1


def test_adr_and_headshot_percentage(demo):
    stats = _by_name(compute_player_stats(demo))
    assert stats["Alice"].adr == pytest.approx(200 / 3)
    assert stats["Alice"].hs_pct == pytest.approx(50.0)
    assert stats["Carol"].adr == pytest.approx(120 / 3)
    assert stats["Carol"].hs_pct == pytest.approx(0.0)
    assert all(player.rounds == 3 for player in stats.values())


def test_flash_assists_and_utility_damage(demo):
    stats = _by_name(compute_player_stats(demo))
    assert stats["Alice"].flash_assists == 1
    assert stats["Carol"].flash_assists == 0
    assert stats["Carol"].utility_damage == 40
    assert stats["Alice"].utility_damage == 0
    assert stats["Alice"].steamid == 1


def test_opening_kills_deaths_and_multi_kills(demo):
    stats = _by_name(compute_player_stats(demo))
    assert stats["Alice"].opening_kills == 1
    assert stats["Alice"].opening_deaths == 1
    assert stats["Alice"].multi_kills == 1
    assert stats["Bob"].opening_kills == 1
    assert stats["Bob"].opening_deaths == 1
    assert stats["Carol"].multi_kills == 1
    assert stats["Carol"].opening_kills == 0


def test_round_filtering(demo):
    first_round = _by_name(compute_player_stats(demo, rounds=[1]))
    assert first_round["Alice"].kills == 2
    assert first_round["Alice"].deaths == 0
    assert first_round["Alice"].assists == 0
    assert first_round["Carol"].assists == 1
    assert first_round["Alice"].adr == pytest.approx(200.0)
    assert first_round["Alice"].hs_pct == pytest.approx(50.0)
    assert first_round["Alice"].opening_kills == 1
    assert first_round["Alice"].multi_kills == 1
    assert first_round["Alice"].rounds == 1
    assert first_round["Alice"].flash_assists == 0
    assert first_round["Bob"].deaths == 1
    assert first_round["Bob"].adr == pytest.approx(0.0)
    assert first_round["Carol"].kills == 0

    second_round = _by_name(compute_player_stats(demo, rounds=[2]))
    assert second_round["Alice"].opening_deaths == 1
    assert second_round["Bob"].opening_kills == 1
    assert second_round["Carol"].kills == 2
    assert second_round["Carol"].multi_kills == 1
    assert second_round["Carol"].utility_damage == 40
    assert second_round["Carol"].rounds == 1


def test_stats_to_dataframe_columns():
    frame = stats_to_dataframe([])
    assert list(frame.columns) == [
        "Player", "K", "D", "A", "K/D", "ADR", "HS%", "Util DMG", "Flash Asst",
        "Open K", "Open D", "Multi-K", "Rounds",
    ]
    assert frame.empty