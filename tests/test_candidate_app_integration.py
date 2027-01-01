import unittest

from main import app, CandidateMatchRequest, _candidate_payload
from ui import UI_HTML


class CandidateAppIntegrationTests(unittest.TestCase):
    def test_backend_exposes_candidate_routes_only(self):
        paths = {route.path for route in app.routes}
        self.assertIn("/candidate/predict", paths)
        self.assertIn("/candidate/checkpoint", paths)
        self.assertNotIn("/predict", paths)
        self.assertNotIn("/project", paths)

    def test_cricbuzz_toss_is_used_only_when_team_and_decision_are_valid(self):
        match = {
            "team1": "India", "team2": "Australia",
            "model_category": "T20I", "model_gender": "male",
            "model_format": "T20I", "venue": "Melbourne Cricket Ground",
            "model_match_date": "2027-01-01",
            "toss_winner": "Australia", "toss_decision": "bowl",
            "status": "Live", "state": "In Progress",
            "match_result": "",
        }
        payload = _candidate_payload(match)
        self.assertEqual(payload["toss_winner"], "Australia")
        self.assertEqual(payload["toss_decision"], "bowl")
        self.assertEqual(payload["first_innings_batting_team"], "India")
        match["toss_winner"] = "Unknown Team"
        payload = _candidate_payload(match)
        self.assertNotIn("toss_winner", payload)
        self.assertNotIn("first_innings_batting_team", payload)

    def test_match_status_fields_are_preserved_for_runtime_safety(self):
        request = CandidateMatchRequest(
            team1="India", team2="Australia", category="T20I", gender="male",
            format_type="T20I", venue="Melbourne", match_date="2025-01-01",
            status="DLS revised target", state="In Progress",
        )
        self.assertEqual(request.status, "DLS revised target")
        self.assertEqual(request.state, "In Progress")

    def test_homepage_uses_candidate_endpoints(self):
        self.assertIn("/candidate/predict", UI_HTML)
        self.assertIn("/candidate/checkpoint", UI_HTML)
        self.assertNotIn("/project?", UI_HTML)
        self.assertNotIn("/predict?", UI_HTML)


if __name__ == "__main__":
    unittest.main()
