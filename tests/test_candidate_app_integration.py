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
        self.assertNotIn("/predict", paths)

    def test_health_endpoint_is_healthy(self):
        self.assertEqual(main.health(), {"status": "healthy"})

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
