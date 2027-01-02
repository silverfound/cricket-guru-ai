import unittest
from unittest.mock import patch

from scraper import _checkpoint_actuals_from_commentary, _extract_full_commentary, _extract_full_commentary_page_details, _extract_pitch_report, _full_commentary_url_from_match_page, enrich_cricbuzz_match


def _full_commentary_html():
    thunder = [
        "Matthew Gilkes", "David Warner(c)", "Cameron Bancroft", "Hugo Burdon",
        "Chris Green", "Sam Billings(w)", "Daniel Sams", "Tom Andrews",
        "Trent Boult", "Lockie Ferguson", "Tanveer Sangha"
    ]
    scorchers = [
        "Mitchell Marsh (Designated batter)", "Aneurin Donald(w)", "Cooper Connolly",
        "Zak Crawley", "Aaron Hardie", "Ashton Turner(c)", "Will Malajczuk",
        "Ashton Agar", "Lance Morris", "Joel Paris", "Mahli Beardman",
        "Calvin Harrison (Designated fielder)"
    ]
    pitch_one = (
        "This looks like an excellent batting surface with a visible green tinge. "
        "The extra grass should give the fast bowlers something early, while the "
        "dryness underneath should help the pitch remain firm and true."
    )
    pitch_two = (
        "There should be good pace and carry for the quicks, but batters who settle "
        "in can score freely. The ground has recently produced strong first-innings "
        "totals, so a score around 190 would keep the side batting first competitive."
    )
    return f"""
    <html><body>
      <div class="commentary-teams">
        <p>Teams:</p>
        <p>Sydney Thunder (Playing XI): {", ".join(thunder)} (No - Designated batter/Designated fielder)</p>
        <p>Perth Scorchers (Playing XI): {", ".join(scorchers)}</p>
      </div>
      <div class="commentary-toss">
        <p>Sydney Thunder have won the toss and have opted to bat</p>
      </div>
      <div class="commentary-pitch">
        <p>Pitch Report | Mark Waugh &amp; Brett Lee: {pitch_one}</p>
        <p>{pitch_two}</p>
      </div>
      <div class="commentary-next"><p>The Hurricanes remain winless in the tournament.</p></div>
    </body></html>
    """


class CricbuzzFullCommentaryParserTests(unittest.TestCase):
    def test_resolves_dedicated_full_commentary_tab_url(self):
        html = (
            '<a href="/live-cricket-full-commentary/167573/'
            'syt-vs-prs-21st-match-big-bash-league-2026-27">Full Commentary</a>'
        )
        self.assertEqual(
            _full_commentary_url_from_match_page(html, "167573"),
            "https://www.cricbuzz.com/live-cricket-full-commentary/167573/"
            "syt-vs-prs-21st-match-big-bash-league-2026-27",
        )

    def test_reads_confirmed_xi_from_teams_section_including_designated_fielder(self):
        details = _extract_full_commentary_page_details(
            _full_commentary_html(), "Sydney Thunder", "Perth Scorchers"
        )
        thunder = [p for p in details["playing_xi"] if p["team_name"] == "Sydney Thunder"]
        scorchers = [p for p in details["playing_xi"] if p["team_name"] == "Perth Scorchers"]

        self.assertTrue(details["playing_xi_available"])
        self.assertEqual(len(thunder), 11)
        self.assertEqual(len(scorchers), 12)
        self.assertEqual(thunder[1]["name"], "David Warner(c)")
        self.assertTrue(thunder[1]["captain"])
        self.assertTrue(thunder[5]["keeper"])
        self.assertEqual(scorchers[-1]["name"], "Calvin Harrison (Designated fielder)")
        self.assertNotIn("No - Designated", " ".join(p["name"] for p in thunder))

    def test_reads_toss_and_full_pitch_report_from_same_commentary_page(self):
        details = _extract_full_commentary_page_details(
            _full_commentary_html(), "Sydney Thunder", "Perth Scorchers"
        )
        self.assertEqual(details["toss_winner"], "Sydney Thunder")
        self.assertEqual(details["toss_decision"], "bat")
        self.assertIn("green tinge", details["pitch_report"])
        self.assertIn("score around 190", details["pitch_report"])
        self.assertNotIn("Hurricanes remain winless", details["pitch_report"])


    def test_extracts_exact_checkpoint_actuals_from_over_break_commentary(self):
        payload = {
            "commentary": [{
                "inningsId": 1,
                "commentaryList": [
                    {"commText": "End of over", "overNumber": 6, "overSeparator": {
                        "overNum": 6, "battingTeamName": "Sydney Thunder", "score": 48, "wickets": 1
                    }},
                    {"commText": "End of over", "overNumber": 7, "overSeparator": {
                        "overNum": 7, "battingTeamName": "Sydney Thunder", "score": 56, "wickets": 2
                    }},
                    {"overNumber": 10, "overSeparator": {
                        "overNum": 10, "battingTeamName": "Sydney Thunder", "score": "79/3"
                    }},
                ]
            }]
        }
        entries = _extract_full_commentary(payload, innings_id=1)
        actuals = _checkpoint_actuals_from_commentary(entries, {"model_format": "T20"}, 1)
        self.assertEqual([x["balls"] for x in actuals], [36, 60])
        self.assertEqual([x["score"] for x in actuals], [48, 79])
        self.assertEqual([x["wickets"] for x in actuals], [1, 3])
        self.assertEqual(actuals[0]["batting_team"], "Sydney Thunder")

    def test_odi_checkpoint_actuals_use_ten_over_intervals(self):
        entries = [
            {"over": 10, "over_separator": {"overNum": 10, "score": 62, "wickets": 1}},
            {"over": 20, "over_separator": {"overNum": 20, "score": 108, "wickets": 2}},
            {"over": 35, "over_separator": {"overNum": 35, "score": 180, "wickets": 3}},
            {"over": 40, "over_separator": {"overNum": 40, "score": 205, "wickets": 4}},
            {"over": 50, "over_separator": {"overNum": 50, "score": 260, "wickets": 8}},
        ]
        actuals = _checkpoint_actuals_from_commentary(entries, {"model_format": "ODI"}, 1)
        self.assertEqual([x["balls"] for x in actuals], [60, 120, 240, 300])

    def test_does_not_promote_squad_lists_without_playing_xi_labels(self):
        html = """
        <html><body><div>Squads:</div>
        <div>Sydney Thunder Squad: Player A, Player B, Player C</div>
        <div>Perth Scorchers Squad: Player D, Player E, Player F</div>
        </body></html>
        """
        details = _extract_full_commentary_page_details(
            html, "Sydney Thunder", "Perth Scorchers"
        )
        self.assertEqual(details["playing_xi"], [])
        self.assertFalse(details["playing_xi_available"])


    def test_extracts_explicit_pitch_report_from_cricbuzz_json(self):
        payload = {
            "matchInfo": {
                "pitchReport": {
                    "description": "A firm surface with even bounce and a little early seam movement."
                }
            }
        }
        self.assertIn("firm surface", _extract_pitch_report(payload))

    @patch("scraper._fetch_full_commentary_page_details")
    @patch("scraper._cricbuzz_extra_match_data")
    @patch("scraper._cricbuzz_json")
    def test_enrichment_uses_full_commentary_page_pitch_report(self, cricbuzz_json, extra_data, page_details):
        cricbuzz_json.return_value = {
            "matchHeader": {
                "team1": {"teamName": "Sydney Thunder"},
                "team2": {"teamName": "Perth Scorchers"},
                "seriesName": "Big Bash League",
                "tossResults": {},
            },
            "miniscore": {},
        }
        extra_data.return_value = {"playing_xi": [], "playing_xi_available": False}
        page_details.return_value = ({
            "pitch_report": "The surface is dry and should assist spin later in the match.",
            "pitch_report_source": "Cricbuzz Full Commentary page",
            "toss_winner": "",
            "toss_decision": "",
        }, 200)
        match = {
            "id": "123456",
            "category": "live",
            "team1": "Sydney Thunder",
            "team2": "Perth Scorchers",
            "format": "T20",
            "title": "Sydney Thunder vs Perth Scorchers",
            "startDate": "2027-01-02",
        }

        enriched = enrich_cricbuzz_match(match)

        self.assertTrue(enriched["pitch_report_available"])
        self.assertIn("dry", enriched["pitch_report"])
        self.assertEqual(enriched["pitch_report_source"], "Cricbuzz Full Commentary page")
        self.assertEqual(enriched["pitch_report_http_status"], 200)
        page_details.assert_called_once_with("123456", "Sydney Thunder", "Perth Scorchers")


if __name__ == "__main__":
    unittest.main()
