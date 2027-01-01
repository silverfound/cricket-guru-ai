import unittest
from unittest.mock import patch

import main


class DataServiceIntegrationTests(unittest.TestCase):
    def test_service_exposes_data_routes_only(self):
        paths = {route.path for route in main.app.routes}
        self.assertIn("/health", paths)
        self.assertIn("/matches", paths)
        self.assertIn("/live", paths)
        self.assertNotIn("/candidate/predict", paths)
        self.assertNotIn("/candidate/checkpoint", paths)
        self.assertIn("/predict", paths)
        self.assertIn("/checkpoint", paths)

    def test_health_endpoint_is_healthy(self):
        self.assertEqual(main.health(), {"status": "healthy"})


    @patch("candidate_runtime.predict_match", return_value={"status": "ok"})
    def test_prediction_endpoint_uses_existing_candidate_runtime(self, predict):
        payload = {
            "team1": "India", "team2": "Australia", "category": "ODI",
            "gender": "male", "format_type": "ODI",
            "venue": "Melbourne Cricket Ground, Melbourne",
            "match_date": "2027-01-02", "competition": "International",
        }
        self.assertEqual(main.predict(payload)["status"], "ok")
        predict.assert_called_once_with(payload)

    @patch("candidate_runtime.predict_checkpoint", return_value={"available": True, "innings": 1})
    def test_checkpoint_endpoint_uses_existing_checkpoint_runtime(self, predict):
        payload = {"innings": 1, "score": 50, "wickets": 2}
        self.assertTrue(main.checkpoint(payload)["available"])
        predict.assert_called_once_with(payload)

    @patch("main.get_debug", return_value={"cricbuzz": 200})
    @patch("main.fetch_all_matches")
    def test_matches_endpoint_preserves_all_lifecycle_groups(self, fetch, _debug):
        fetch.return_value = [
            {"id": "live-1", "category": "live"},
            {"id": "upcoming-1", "category": "upcoming"},
            {"id": "finished-1", "category": "finished"},
        ]
        result = main.matches()
        self.assertEqual(result["counts"], {"live": 1, "upcoming": 1, "finished": 1})
        self.assertEqual(result["tabs"]["live"][0]["id"], "live-1")
        self.assertEqual(result["tabs"]["upcoming"][0]["id"], "upcoming-1")
        self.assertEqual(result["tabs"]["finished"][0]["id"], "finished-1")
        self.assertEqual(result["debug"], {"cricbuzz": 200})

    @patch("main.fetch_all_matches")
    def test_live_endpoint_returns_only_live_matches(self, fetch):
        fetch.return_value = [
            {"id": "live-1", "category": "live"},
            {"id": "upcoming-1", "category": "upcoming"},
            {"id": "finished-1", "category": "finished"},
        ]
        self.assertEqual(main.live_only(), {
            "count": 1,
            "matches": [{"id": "live-1", "category": "live"}],
        })


if __name__ == "__main__":
    unittest.main()
