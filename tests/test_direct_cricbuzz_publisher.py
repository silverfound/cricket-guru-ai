import unittest
from unittest.mock import patch
from scripts import publish_production_snapshot as publisher
class DirectCricbuzzPublisherTests(unittest.TestCase):
 def test_groups_matches_and_forces_fresh_fetch(self):
  matches=[{"id":"live","category":"live"},{"id":"upcoming","category":"upcoming"},{"id":"finished","category":"finished"}]
  statuses={"https://www.cricbuzz.com/cricket-match/live-scores":200}
  with patch.object(publisher,"fetch_all_matches",return_value=matches) as fetch,patch.object(publisher,"get_debug",return_value=statuses):
   tabs=publisher._fetch_source_tabs()
  fetch.assert_called_once_with(force=True)
  self.assertEqual([m["id"] for m in tabs["live"]],["live"])
  self.assertEqual([m["id"] for m in tabs["upcoming"]],["upcoming"])
  self.assertEqual([m["id"] for m in tabs["finished"]],["finished"])
 def test_fails_safely_when_no_valid_cricbuzz_matches(self):
  with patch.object(publisher,"fetch_all_matches",return_value=[]),patch.object(publisher,"get_debug",return_value={"cricbuzz":403}):
   with self.assertRaises(RuntimeError):publisher._fetch_source_tabs()
if __name__=="__main__":unittest.main()
