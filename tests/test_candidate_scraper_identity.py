import unittest

from scraper import candidate_model_identity


class CandidateScraperIdentityTests(unittest.TestCase):
    def test_international_t20_is_not_misclassified_as_league(self):
        result = candidate_model_identity(
            "India", "Australia", "T20", "India tour of Australia",
            "India vs Australia", "1735689600000", "Melbourne"
        )
        self.assertEqual(result["model_category"], "T20I")
        self.assertEqual(result["model_format"], "T20I")
        self.assertEqual(result["model_gender"], "male")
        self.assertEqual(result["model_match_date"], "2025-01-01")

    def test_womens_t20_league_is_separated(self):
        result = candidate_model_identity(
            "Mumbai Indians Women", "Delhi Capitals Women", "T20",
            "Women's Premier League", "WPL Match", "1735689600000", "Mumbai"
        )
        self.assertEqual(result["model_category"], "T20_LEAGUE")
        self.assertEqual(result["model_gender"], "female")

    def test_hundred_uses_five_ball_format_identity(self):
        result = candidate_model_identity(
            "London Spirit Women", "Oval Invincibles Women", "100",
            "The Hundred", "The Hundred Final", "1735689600000", "London"
        )
        self.assertEqual(result["model_category"], "THE_HUNDRED")
        self.assertEqual(result["model_format"], "100BALL")
        self.assertEqual(result["model_gender"], "female")

    def test_domestic_odi_is_not_mapped_to_international_odi(self):
        result = candidate_model_identity(
            "Surrey", "Kent", "ODI", "County Championship",
            "Surrey vs Kent", "1735689600000", "London"
        )
        self.assertIsNone(result["model_category"])
        self.assertIsNone(result["model_format"])


if __name__ == "__main__":
    unittest.main()
