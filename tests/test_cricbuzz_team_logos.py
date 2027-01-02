import json
import unittest

from scraper import cricbuzz_team_image_id, cricbuzz_team_logo_url, parse_next_flight


class CricbuzzTeamLogoTests(unittest.TestCase):
    def test_builds_logo_url_only_from_numeric_cricbuzz_image_id(self):
        self.assertEqual(cricbuzz_team_image_id({"imageId": 776162}), "776162")
        self.assertEqual(
            cricbuzz_team_logo_url("776162"),
            "https://static.cricbuzz.com/a/img/v1/i1/c776162/i.jpg",
        )
        self.assertEqual(cricbuzz_team_logo_url("not-an-id"), "")
        self.assertEqual(cricbuzz_team_image_id({"imageId": None}), "")

    def test_listing_parser_preserves_both_team_image_ids_and_logo_urls(self):
        match_info = {
            "matchId": 167573,
            "matchDesc": "21st Match",
            "matchFormat": "T20",
            "seriesName": "Big Bash League 2026-27",
            "stateTitle": "Preview",
            "status": "Match starts at 08:15 GMT",
            "startDate": "1798877700000",
            "team1": {
                "teamId": 100,
                "teamName": "Sydney Thunder",
                "teamSName": "SYT",
                "imageId": 776162,
            },
            "team2": {
                "teamId": 101,
                "teamName": "Perth Scorchers",
                "teamSName": "PRS",
                "imageId": 776163,
            },
            "venueInfo": {"ground": "Sydney Showground Stadium", "city": "Sydney"},
        }
        html_chunk = json.dumps(json.dumps({"matchInfo": match_info}))
        html = f"self.__next_f.push([1,{html_chunk}])"

        matches = parse_next_flight(html)

        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match["team1_image_id"], "776162")
        self.assertEqual(match["team2_image_id"], "776163")
        self.assertEqual(
            match["team1_logo"],
            "https://static.cricbuzz.com/a/img/v1/i1/c776162/i.jpg",
        )
        self.assertEqual(
            match["team2_logo"],
            "https://static.cricbuzz.com/a/img/v1/i1/c776163/i.jpg",
        )


if __name__ == "__main__":
    unittest.main()
