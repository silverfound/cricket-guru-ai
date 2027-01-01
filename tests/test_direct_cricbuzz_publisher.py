import unittest
from unittest.mock import patch

from scripts import publish_production_snapshot as publisher


LISTING_URLS = (
    "https://www.cricbuzz.com/cricket-match/live-scores",
    "https://www.cricbuzz.com/cricket-schedule/upcoming-series/international",
    "https://www.cricbuzz.com/cricket-schedule/upcoming-series/league",
)


class DirectCricbuzzPublisherTests(unittest.TestCase):
    def test_groups_matches_and_forces_fresh_fetch(self):
        matches = [
            {"id": "live", "category": "live"},
            {"id": "upcoming", "category": "upcoming"},
            {"id": "finished", "category": "finished"},
        ]
        statuses = {url: 200 for url in LISTING_URLS}
        with patch.object(publisher, "fetch_all_matches", return_value=matches) as fetch, patch.object(
            publisher, "get_debug", return_value=statuses
        ):
            tabs = publisher._fetch_source_tabs()
        fetch.assert_called_once_with(force=True)
        self.assertEqual([m["id"] for m in tabs["live"]], ["live"])
        self.assertEqual([m["id"] for m in tabs["upcoming"]], ["upcoming"])
        self.assertEqual([m["id"] for m in tabs["finished"]], ["finished"])

    def test_refuses_partial_listing_coverage(self):
        statuses = {url: 200 for url in LISTING_URLS}
        statuses[LISTING_URLS[2]] = 403
        with patch.object(publisher, "fetch_all_matches", return_value=[{"id": "live", "category": "live"}]), patch.object(
            publisher, "get_debug", return_value=statuses
        ):
            with self.assertRaisesRegex(RuntimeError, "partial snapshot"):
                publisher._fetch_source_tabs()

    def test_fails_safely_when_no_valid_cricbuzz_matches(self):
        statuses = {url: 200 for url in LISTING_URLS}
        with patch.object(publisher, "fetch_all_matches", return_value=[]), patch.object(
            publisher, "get_debug", return_value=statuses
        ):
            with self.assertRaisesRegex(RuntimeError, "no valid matches"):
                publisher._fetch_source_tabs()


if __name__ == "__main__":
    unittest.main()
