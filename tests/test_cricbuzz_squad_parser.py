import json

from scraper import _extract_playing_xi, _extract_playing_xi_from_squad_html


def _team(team_id, team_name, prefix):
    return {
        "team": {"teamId": team_id, "teamName": team_name},
        "players": {
            "playing XI": [
                {
                    "id": team_id * 100 + i,
                    "name": f"{prefix} Player {i}",
                    "role": "Batter",
                    "captain": i == 1,
                    "keeper": i == 2,
                    "substitute": False,
                }
                for i in range(1, 12)
            ],
            "bench": [{"id": 999, "name": f"{prefix} Bench", "substitute": True}],
        },
    }


def _squad_html(team1=None, team2=None):
    payload = (
        "3:$undefined\\n"
        + '"team1":' + json.dumps(team1 or _team(1, "Team One", "One"))
        + ',"team2":' + json.dumps(team2 or _team(2, "Team Two", "Two"))
    )
    return "<script>self.__next_f.push([1," + json.dumps(payload) + "])</script>"


def test_extracts_only_both_confirmed_playing_xis_from_next_data():
    xi = _extract_playing_xi_from_squad_html(_squad_html())

    assert len(xi) == 22
    assert sum(player["team_name"] == "Team One" for player in xi) == 11
    assert sum(player["team_name"] == "Team Two" for player in xi) == 11
    assert all("Bench" not in player["name"] for player in xi)
    assert xi[0]["player_id"] == 101
    assert xi[0]["captain"] is True


def test_does_not_mark_incomplete_team_xi_as_available():
    team1 = _team(1, "Team One", "One")
    team1["players"]["playing XI"].pop()

    assert _extract_playing_xi_from_squad_html(_squad_html(team1=team1)) == []


def test_generic_parser_reads_cricbuzz_playing_xi_category_and_skips_substitute():
    payload = {
        "players": {
            "playing XI": [
                {"id": 1, "name": "Confirmed Player", "substitute": False},
                {"id": 2, "name": "Impact Substitute", "substitute": True},
            ]
        }
    }

    xi = _extract_playing_xi(payload)

    assert [player["name"] for player in xi] == ["Confirmed Player"]
