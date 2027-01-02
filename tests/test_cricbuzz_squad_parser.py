import json
import unittest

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


class CricbuzzSquadParserTests(unittest.TestCase):
    def test_extracts_only_both_confirmed_playing_xis_from_next_data(self):
        xi = _extract_playing_xi_from_squad_html(_squad_html())
        self.assertEqual(len(xi), 22)
        self.assertEqual(sum(player["team_name"] == "Team One" for player in xi), 11)
        self.assertEqual(sum(player["team_name"] == "Team Two" for player in xi), 11)
        self.assertTrue(all("Bench" not in player["name"] for player in xi))
        self.assertEqual(xi[0]["player_id"], 101)
        self.assertIs(xi[0]["captain"], True)

    def test_does_not_mark_incomplete_team_xi_as_available(self):
        team1 = _team(1, "Team One", "One")
        team1["players"]["playing XI"].pop()
        self.assertEqual(_extract_playing_xi_from_squad_html(_squad_html(team1=team1)), [])

    def test_accepts_twelve_explicit_playing_xi_entries_but_not_bench(self):
        team2 = _team(2, "Team Two", "Two")
        team2["players"]["playing XI"].append({
            "id": 212, "name": "Two Designated Fielder", "role": "Fielder",
            "captain": False, "keeper": False, "substitute": False,
        })
        xi = _extract_playing_xi_from_squad_html(_squad_html(team2=team2))
        self.assertEqual(len(xi), 23)
        self.assertEqual(sum(player["team_name"] == "Team Two" for player in xi), 12)
        self.assertTrue(any(player["name"] == "Two Designated Fielder" for player in xi))
        self.assertTrue(all("Bench" not in player["name"] for player in xi))

    def test_generic_parser_reads_cricbuzz_playing_xi_category_and_skips_substitute(self):
        payload = {
            "players": {
                "playing XI": [
                    {"id": 1, "name": "Confirmed Player", "substitute": False},
                    {"id": 2, "name": "Impact Substitute", "substitute": True},
                ]
            }
        }
        xi = _extract_playing_xi(payload)
        self.assertEqual([player["name"] for player in xi], ["Confirmed Player"])


if __name__ == "__main__":
    unittest.main()
