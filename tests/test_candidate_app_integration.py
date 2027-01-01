import unittest

from main import app
from ui import UI_HTML


class CandidateAppIntegrationTests(unittest.TestCase):
    def test_backend_exposes_candidate_routes_only(self):
        paths = {route.path for route in app.routes}
        self.assertIn("/candidate/predict", paths)
        self.assertIn("/candidate/checkpoint", paths)
        self.assertNotIn("/predict", paths)
        self.assertNotIn("/project", paths)

    def test_homepage_uses_candidate_endpoints(self):
        self.assertIn("/candidate/predict", UI_HTML)
        self.assertIn("/candidate/checkpoint", UI_HTML)
        self.assertNotIn("/project?", UI_HTML)
        self.assertNotIn("/predict?", UI_HTML)


if __name__ == "__main__":
    unittest.main()
